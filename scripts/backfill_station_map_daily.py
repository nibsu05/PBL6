"""Compute remaining periods from preserved inputs of an earlier daily issue."""

import argparse
from datetime import date
import gzip
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.run_gfs_window import predict_frame
from src.gfs_window import BASE, OLD, read_json, save_parquet, sha, write_json
from src.gfs_window_live import input_frame, parse_live_day, source_context
from src.gfs_window_runtime import check_live_freeze
from src.vrain_download import process_lock


def saved_gauges(directory, issue, roster):
    aliases = read_json(directory / 'station_aliases_private.json')
    index = {(item['channel'], item['day']): item for item in
             read_json(directory / 'retrieval_manifest_private.json')}
    end = issue.tz_convert('Asia/Ho_Chi_Minh').normalize().tz_localize(None)
    parsed, source_records = {}, []
    for day in pd.date_range(end=end, periods=8).strftime('%Y-%m-%d'):
        for channel in ('legacy', 'modern'):
            record = index[channel, day]
            source = directory / 'responses' / f'{channel}_{day}.json.gz'
            if record['file'] != source.name or record['http_status'] != 200 or sha(source) != record['sha256']:
                raise ValueError('Vrain archive differs from its retrieval manifest')
            data = json.loads(gzip.decompress(source.read_bytes()))
            parsed[channel, day] = parse_live_day(data, day, aliases[channel], roster)
            source_records.append(record)
    return parsed, source_records


def saved_gfs(directory, issue, stations):
    report = read_json(directory / 'report.json')
    finished = pd.Timestamp(report['checked_vietnam']) + pd.Timedelta(seconds=report['runtime_seconds'])
    if (report['status'] != 'passed' or report['decoded_fields'] != 19
            or pd.Timestamp(report['cycle']) != issue.normalize() or finished >= issue):
        raise ValueError('GFS cache must be from the original cycle decoded before the issue time')
    source = directory / 'gfs_station_inputs.npz'
    with np.load(source, allow_pickle=False) as cache:
        if cache['station_ids'].tolist() != stations:
            raise ValueError('GFS station order differs from the model cohort')
        fields = dict(rain_day_mm=cache['rain_day_mm'], met=cache['met'], met_names=cache['met_names'].tolist())
    return fields, {**report, 'sha256': sha(source)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--issue-day', type=date.fromisoformat, required=True)
    parser.add_argument('--gfs-dir', type=Path, required=True)
    parser.add_argument('--gauge-dir', type=Path, required=True)
    args = parser.parse_args()
    issue = pd.Timestamp(args.issue_day, tz='UTC') + pd.Timedelta(hours=12)
    output = BASE / 'live' / 'supplemental'
    output.mkdir(parents=True, exist_ok=True)
    dest = output / issue.strftime('%Y%m%dT%H%M%SZ')
    with process_lock(output / 'compute.lock'):
        if dest.exists():
            print('Supplemental forecast already exists:', dest)
            return
        release = check_live_freeze()
        registry, _, _ = source_context()
        model_ids = pd.read_csv(OLD / 'cohort_private.csv').canonical_id
        cohort = registry.loc[registry.canonical_id.isin(model_ids)].sort_values('canonical_id').reset_index(drop=True)
        gfs, gfs_record = saved_gfs(args.gfs_dir, issue, cohort.canonical_id.tolist())
        gauges, gauge_records = saved_gauges(args.gauge_dir, issue, registry.canonical_id.tolist())
        retrieved = max(pd.Timestamp(record['retrieved_utc']) for record in gauge_records)
        frame = input_frame(issue, registry, cohort, gauges, gfs, retrieved)
        if frame.empty:
            raise ValueError('No station has seven days of eligible Vrain inputs')
        predictions, _ = predict_frame(frame)
        with TemporaryDirectory(prefix='.predict-', dir=output) as temporary:
            stage = Path(temporary)
            inputs = stage / 'inputs_private.parquet'
            forecast = stage / 'predictions_private.parquet'
            save_parquet(frame, inputs)
            save_parquet(predictions, forecast)
            recorded = pd.Timestamp.now(tz='UTC')
            future = sorted(int(h) for h in frame.horizon.unique()
                            if recorded < issue + pd.Timedelta(days=int(h) - 1))
            if not issue < recorded or not future:
                raise ValueError('The remaining full forecast periods must start after computation')
            manifest = dict(status='computed_after_issue', selected_case='B', truth_seen=False,
                            issue_utc=issue.isoformat(), recorded_utc=recorded.isoformat(),
                            observation_cutoff_utc=(issue - pd.Timedelta(hours=1)).isoformat(),
                            truth_due_utc=(issue + pd.Timedelta(days=3)).isoformat(),
                            station_count=int(frame.station_id.nunique()), rows=len(frame),
                            horizons=future, input_sha256=sha(inputs), forecast_sha256=sha(forecast),
                            model_freeze_sha256=sha(BASE / 'model_freeze.json'),
                            live_source_release_sha256=release, gfs_source=gfs_record,
                            gauge_sources=gauge_records)
            write_json(stage / 'computation.json', manifest)
            if not all(path.resolve().is_relative_to(output.resolve()) for path in (stage, dest)):
                raise ValueError('Supplemental output escaped its workspace')
            stage.rename(dest)
    print(f"Computed {future} for {manifest['station_count']} stations at {recorded.isoformat()}")
    print(dest)


if __name__ == '__main__':
    main()
