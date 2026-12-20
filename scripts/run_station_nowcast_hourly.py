"""Capture an hourly Da Nang forecast and verify it after all six periods end."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import sqlite3
import sys
from time import sleep
from uuid import uuid4

import numpy as np
import pandas as pd
import requests
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from demo.station_map_alerts import AdminAlerts
from demo.station_map_live import read_optional, timestamp
from demo.station_map_nowcast import HOURLY, ISSUE_DELAY, hourly_index, attach_m5, recent_hourly
from demo.station_map_rain_history import COLUMNS, UPDATED_OBSERVATIONS
from scripts.evaluate_station_nowcast import bilstm_forecasts, rain_tree_forecasts, read_fit
from scripts.prepare_station_nowcast_replay import to_depth
from src import station_nowcast as ns, station_nowcast_alerts as alerts
from src.gfs_window import VRAIN, save_parquet, sha, write_json
from src.gfs_window_live import fetch_gauge, load_live_sources, parse_live_day, source_context
from src.verification import contingency_scores, continuous_scores
from src.vrain_download import load_session, process_lock

MODELS = ("LightGBM_R", "BiLSTM_R", "Persistence")
SOURCE = "modern"


def utcnow():
    return datetime.now(timezone.utc)


def hour_at(when):
    return when.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)


def issue_id(when):
    return when.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def report_day(hour):
    local = hour.tz_convert(ns.ZONE)
    return (local.date() + timedelta(days=int(local.hour >= 20))).isoformat()


class Observations:
    """Cache the raw Vrain reporting days read during a single job."""

    def __init__(self, folder):
        self.folder = folder
        self.session = None
        self.registry = None
        self.days = {}

    def connect(self):
        self.session = load_session(VRAIN / "session.dpapi")
        self.registry, self.aliases, self.org = load_live_sources(self.session)

    def matrix(self, clocks):
        if self.registry is None:
            self.connect()
        ids = self.registry.canonical_id.tolist()
        tables, records = [], []
        for day in sorted({report_day(t) for t in clocks}):
            if day not in self.days:
                payload, record = fetch_gauge(self.session, self.org, SOURCE, day, self.folder)
                parsed = parse_live_day(payload, day, self.aliases[SOURCE], ids)
                ticks = parsed["times"].tz_localize(ns.ZONE).tz_convert("UTC")
                rain = np.where(parsed["valid"], parsed["raw"], np.nan)
                available = ticks <= pd.Timestamp(record["retrieved_utc"])
                self.days[day] = pd.DataFrame(rain[available], index=ticks[available], columns=ids), record
            frame, record = self.days[day]
            tables.append(frame)
            records.append(record)
        return pd.concat(tables, verify_integrity=True).reindex(clocks), records

    def close(self):
        if self.session is not None:
            self.session.close()


def model_inputs(matrix, scaler):
    if (len(matrix) != ns.HISTORY or not isinstance(matrix.index, pd.DatetimeIndex)
            or matrix.index.tz is None
            or not matrix.index.equals(pd.date_range(end=matrix.index[-1], periods=ns.HISTORY, freq="h"))):
        raise ValueError("Hourly inference needs 24 completed hours")
    matrix = matrix.reindex(columns=scaler["train_stations"])
    eligible = matrix.columns[(matrix.notna() & matrix.ge(0)).all()].tolist()
    prepared, station_index = [], []
    roster = {sid: i for i, sid in enumerate(scaler["roster"])}
    for sid in eligible:
        station = pd.DataFrame({"period_end_utc": matrix.index, "rain_mm": matrix[sid].to_numpy("float32")})
        row = np.zeros((ns.HISTORY, len(ns.ALL)), dtype=np.float32)
        features = ns.feature_rows(station, ns.FEATURES["R"])
        row[:, :features.shape[1]] = features
        prepared.append(row)
        station_index.extend([roster[sid]] * ns.HISTORY)
    return eligible, prepared, np.asarray(station_index)


def forecast_values(features, station_index, scaler):
    x = np.concatenate(features)
    idx = np.arange(ns.HISTORY - 1, len(x), ns.HISTORY)
    device = torch.device("cpu")
    tensors = ns.WindowTensors(x, np.zeros((len(x), ns.HORIZON), np.float32), station_index,
                               np.asarray(scaler["mean"], np.float32),
                               np.asarray(scaler["std"], np.float32), device)
    return dict(
        LightGBM_R=rain_tree_forecasts(ns.PRIVATE, x, idx, station_index),
        BiLSTM_R=bilstm_forecasts(ns.PRIVATE, tensors, idx, scaler["roster"], ("R",))["BiLSTM_R"],
        Persistence=np.repeat(x[idx, 0, None], ns.HORIZON, axis=1),
    )


def evaluated_m5():
    from scripts.predict_m5_vrain import MODEL_DIR, Predictor

    enabled = read_optional(MODEL_DIR.parent / "enabled.json")
    if not enabled:
        return None
    evaluation = read_optional(MODEL_DIR.parent / "evaluated.json")
    if (not evaluation or enabled["bundle"] != evaluation["bundle"]
            or sha(MODEL_DIR / "manifest.json") != evaluation["bundle"]
            or sha(ROOT / "scripts/predict_m5_vrain.py") != evaluation["forecast_code"]):
        raise ValueError("M5-Vrain release differs from the evaluated version")
    return Predictor()


def supplement_m5(target, result, matrix, origin, source_hash):
    """Add only unstarted windows. Preserve the original LightGBM values and timestamp."""
    if (not result or result.get("m5") or result.get("input_sha256") != source_hash
            or result.get("issue_time") != origin.isoformat()):
        return result
    try:
        model = evaluated_m5()
        if model is None:
            return result
        predicted = model.predict(matrix, origin)
        recorded = utcnow()
        keep = [(i, h) for i, h in enumerate(predicted["leads"])
                if h in result["leads"] and recorded < origin + timedelta(hours=h - 1)]
        if not keep or not predicted["by_station"]:
            return result
        m5 = dict(recorded_utc=recorded.isoformat(), input_sha256=source_hash, version=predicted["version"],
                  missing_clusters=predicted["missing_clusters"], leads=[h for _, h in keep],
                  by_station={sid: [values[i] for i, _ in keep] for sid, values in predicted["by_station"].items()})
        result = dict(result, m5=m5)
        write_json(target, result)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        logging.warning("Could not add supplemental M5-Vrain (%s)", type(error).__name__)
    return result


def forecast_from_saved_rain(state):
    """Fill still-future periods using the most recent completed Vrain rows."""
    now = utcnow()
    current = hour_at(now)
    oldest = current - timedelta(hours=1)
    if any(timestamp(index["issue_utc"]) >= oldest
           for _, index in recent_hourly(state, now, include_previous=True)):
        return None
    histories = sorted((state / "observations").glob("*/retrieval.json"), reverse=True)
    for manifest in histories:
        report = read_optional(manifest)
        if not report or report.get("source") != "Vrain modern":
            continue
        received = timestamp(report["refreshed_utc"])
        latest = timestamp(report["latest_observed_utc"])
        if not oldest <= latest <= current or received > now:
            continue
        archive = manifest.with_name(UPDATED_OBSERVATIONS)
        if report["sha256"] != sha(archive):
            continue
        depths = pd.read_parquet(archive, columns=COLUMNS)
        break
    else:
        return None

    _, scaler = read_fit(ns.PRIVATE)
    for origin in (latest, latest - timedelta(hours=1)):
        if origin < oldest or origin != hour_at(origin):
            return None
        target = state / "supplemental" / (issue_id(origin) + ".json")
        clocks = pd.date_range(end=origin, periods=ns.HISTORY, freq="h")
        recent = depths[depths.period_end_utc.isin(clocks)]
        matrix = recent.pivot(index="period_end_utc", columns="station_id", values="rain_mm").reindex(clocks)
        if target.is_file():
            return supplement_m5(target, read_optional(target), matrix, origin, report["sha256"])
        stations, features, indices = model_inputs(matrix, scaler)
        if stations:
            break
    else:
        return None

    x = np.concatenate(features)
    idx = np.arange(ns.HISTORY - 1, len(x), ns.HISTORY)
    values = rain_tree_forecasts(ns.PRIVATE, x, idx, indices)
    if not np.isfinite(values).all():
        raise ValueError("Invalid cached-input rainfall prediction")
    registry, _, _ = source_context()
    by_id = registry.set_index("canonical_id")
    roster = [dict(id=sid, name=str(by_id.loc[sid, "modern_name"]), lat=float(by_id.loc[sid, "latitude"]),
                   lon=float(by_id.loc[sid, "longitude"])) for sid in scaler["train_stations"]]
    recorded = utcnow()
    leads = [h for h in ns.LEADS if recorded < origin + timedelta(hours=h - 1)]
    if not leads:
        return None
    # Supplemental windows stay out of the scheduled verification archive.
    result = dict(schema_version=1, issue_time=origin.isoformat(), recorded_utc=recorded.isoformat(),
                  valid_until=(origin + timedelta(hours=ns.HORIZON)).isoformat(), leads=leads,
                  stations=roster, input_sha256=report["sha256"],
                  by_station={sid: {"forecasts": {"LightGBM_R": to_depth(values[i])}}
                              for i, sid in enumerate(stations)})
    target.parent.mkdir(parents=True, exist_ok=True)
    write_json(target, result)
    return supplement_m5(target, result, matrix, origin, report["sha256"])


def eligible_for_release(origin, received, recorded):
    return origin <= recorded < origin + ISSUE_DELAY and all(t <= recorded for t in received)


def alert_research(stations, features, indices, forecasts):
    policy = alerts.read_policy()
    x = np.concatenate(features)
    rows = np.arange(ns.HISTORY - 1, len(x), ns.HISTORY)
    probabilities = alerts.predict(ns.rain_tree_features(x, rows, indices), policy)
    flags = alerts.decisions(forecasts["LightGBM_R"], forecasts["Persistence"], probabilities, policy)
    return dict(
        model_manifest_sha256=sha(alerts.ARTIFACTS / "fit_manifest.json"),
        rain_threshold_mm=policy["rain_threshold_mm"], amount_cutoffs=policy["amount_cutoffs"],
        probability_cutoffs=policy["probability_cutoffs"],
        by_station={sid: dict(probability=probabilities[i].tolist(),
                              **{method: predicted[i].tolist() for method, predicted in flags.items()})
                    for i, sid in enumerate(stations)},
    )


def record_m5(state, origin):
    # Opt in only after offline checks. Retain the original six R leads for push
    # and comparisons. A partial cluster must not receive zeros or R as M5.
    from scripts.predict_m5_vrain import snapshot
    folder = state / "issuances" / issue_id(origin)
    target = state / "m5_vrain" / (folder.name + ".json")
    if target.exists():
        return dict(status="already_recorded")
    now = utcnow()
    if not origin <= now < origin + ISSUE_DELAY or not hourly_index(folder, now):
        return dict(status="skipped", reason="outside_window_or_no_inputs")
    model = evaluated_m5()
    if model is None:
        return None
    index, window = snapshot(folder)
    result = model.predict(window, origin)
    recorded = utcnow()
    if recorded >= origin + ISSUE_DELAY:
        return dict(status="skipped", reason="late_prediction")
    if not result["by_station"]:
        return dict(status="skipped", reason="no_complete_cluster")
    result.update(issue_utc=index["issue_utc"], recorded_utc=recorded.isoformat(),
                  input_sha256=index["input_sha256"], forecast_sha256=index["forecast_sha256"])
    write_json(target, result)
    return dict(status="recorded", recorded_utc=result["recorded_utc"], stations=len(result["by_station"]),
                missing_clusters=result["missing_clusters"], version=result["version"])


def record_forecast(state, folder, source, origin, probe):
    clocks = pd.date_range(end=origin, periods=ns.HISTORY, freq="h")
    window, records = source.matrix(clocks)
    fit, scaler = read_fit(ns.PRIVATE)
    stations, features, indices = model_inputs(window, scaler)
    summary = dict(stations=len(stations), stations_expected=len(scaler["train_stations"]),
                   received_utc=max(record["retrieved_utc"] for record in records))
    if not stations:
        return dict(status="blocked", reason="incomplete_24h_history", **summary)

    forecasts = forecast_values(features, indices, scaler)
    if any(not np.isfinite(values).all() or (values < 0).any() for values in forecasts.values()):
        raise ValueError("Invalid rainfall depths")
    research = None
    if (alerts.ARTIFACTS / "fit_manifest.json").is_file():
        try:
            research = alert_research(stations, features, indices, forecasts)
        except (OSError, ValueError, KeyError, RuntimeError) as error:
            summary["alert_research"] = type(error).__name__
        else:
            summary["alert_research"] = "prepared" if probe else "recorded"
    if probe:
        return dict(status="checked", lead_count=ns.HORIZON, **summary)
    if fit["replay_method"] != "LightGBM_R":
        raise ValueError("Unexpected default hourly model")
    series = {sid: {"forecasts": {m: to_depth(forecasts[m][i]) for m in MODELS}}
              for i, sid in enumerate(stations)}
    by_id = source.registry.set_index("canonical_id")
    roster = [dict(id=sid, name=str(by_id.loc[sid, "modern_name"]),
                   lat=float(by_id.loc[sid, "latitude"]), lon=float(by_id.loc[sid, "longitude"]))
              for sid in scaler["train_stations"]]
    data = dict(schema_version=1, issue_time=origin.isoformat(), stations=roster, by_station=series,
                valid_until=(origin + timedelta(hours=6)).isoformat())
    if research is not None:
        data["alert_research"] = research
    predictions = folder / "forecast_private.json"
    inputs = folder / "inputs_private.parquet"
    write_json(predictions, data)
    # Keep valid observations even if a gap in hours 14–24 excludes a station
    # from LightGBM R. M5 needs only the latest 13 observations in its cluster.
    frame = (window.reindex(columns=scaler["train_stations"]).rename_axis(index="period_end_utc", columns="station_id")
             .stack().dropna().rename("rain_mm"))
    save_parquet(frame.reset_index(), inputs)
    recorded = utcnow()
    received = [timestamp(record["retrieved_utc"]) for record in records]
    if not eligible_for_release(origin, received, recorded):
        return dict(status="blocked", reason="late_source", **summary)
    index = dict(schema_version=1, status="recorded", issue_utc=origin.isoformat(), recorded_utc=recorded.isoformat(),
                 source=SOURCE, truth_due_utc=data["valid_until"], forecast_sha256=sha(predictions),
                 input_sha256=sha(inputs), model_manifest_sha256=sha(ns.PRIVATE / "fit_manifest.json"),
                 gauge_sources=records, **summary)
    write_json(folder / "issuance.json", index)
    if not eligible_for_release(origin, received, utcnow()):
        return dict(status="blocked", reason="late_source", **summary)
    destination = state / "issuances" / issue_id(origin)
    destination.parent.mkdir(parents=True, exist_ok=True)
    folder.rename(destination)
    return dict(status="recorded", recorded_utc=recorded.isoformat(), lead_count=ns.HORIZON, **summary)


def score_forecast(frame, forecasts):
    results = []
    optional = ("M5_Vrain",) if any("M5_Vrain" in r["forecasts"] for r in forecasts.values()) else ()
    for model in MODELS + optional:
        for lead, (_, target) in enumerate(frame.iterrows(), 1):
            prediction = np.asarray([forecasts[s]["forecasts"].get(model, [None]*6)[lead - 1]
                                     for s in frame.columns], dtype=float)
            valid = target.notna().to_numpy() & np.isfinite(prediction)
            if not valid.any():
                continue
            observed = target.to_numpy()[valid]
            predicted = prediction[valid]
            amount = continuous_scores(observed, predicted)
            for threshold in (1, 5):
                record = dict(model=model, lead=lead, **amount, **contingency_scores(observed, predicted, threshold))
                results.append({k: None if isinstance(v, float) and not np.isfinite(v) else v for k, v in record.items()})
    return results


def score_alerts(frame, research):
    if not research:
        return []
    y = frame.to_numpy().T
    observed = y >= research["rain_threshold_mm"]
    station_rows = [research["by_station"][station] for station in frame.columns]
    result = []
    for j, lead in enumerate(ns.LEADS):
        valid = np.isfinite(y[:, j])
        if not valid.any():
            continue
        for method in alerts.METHODS:
            flags = np.asarray([row[method][j] for row in station_rows], dtype=bool)
            metrics = alerts.event_metrics(int(valid.sum()), *alerts.counts(observed[valid, j], flags[valid]))
            result.append(dict(method=method, lead_hour=lead, **metrics))
    return result


def verify_due(state, source, now):
    checked = 0
    for folder in sorted((state / "issuances").glob("*")):
        index = hourly_index(folder, now)
        result = folder / "verification_private.json"
        if not index or result.exists() or now < timestamp(index["truth_due_utc"]):
            continue
        origin = timestamp(index["issue_utc"])
        path = folder / "forecast_private.json"
        data = read_optional(path)
        if not data or sha(path) != index["forecast_sha256"] or data.get("issue_time") != index["issue_utc"]:
            continue
        hours = pd.date_range(start=origin + timedelta(hours=1), periods=ns.HORIZON, freq="h")
        truth, records = source.matrix(hours)
        baseline = list(data["by_station"])
        m5_time = attach_m5(folder, index, data["by_station"], now, {s["id"] for s in data["stations"]})
        truth = truth.reindex(columns=list(data["by_station"]))
        if not truth.notna().any(axis=1).all():
            continue
        write_json(result, dict(
            issue_utc=origin.isoformat(), verified_utc=utcnow().isoformat(),
            **({"m5_recorded_utc": m5_time} if m5_time else {}),
            forecast_sha256=index["forecast_sha256"], gauge_sources=records,
            source_folder=source.folder.relative_to(state).as_posix(),
            by_station={sid: to_depth(truth[sid]) for sid in truth},
            observed_cells=int(truth.notna().sum().sum()),
            alert_research=score_alerts(truth[baseline], data.get("alert_research")),
            metrics=score_forecast(truth, data["by_station"])))
        checked += 1
    return checked


def fresh_attempt(state, origin):
    folder = state / "attempts" / f"{issue_id(origin)}_{uuid4().hex[:8]}"
    folder.mkdir(parents=True)
    return folder


def run_forecast(state, origin, probe):
    deadline = origin + ISSUE_DELAY
    if not probe and (state / "issuances" / issue_id(origin) / "issuance.json").is_file():
        return dict(status="already_recorded")
    if not probe and utcnow() >= deadline:
        return dict(status="skipped", reason="outside_hourly_window")
    attempts = []
    for attempt in range(1 if probe else 3):
        started = utcnow()
        source = Observations(fresh_attempt(state, origin))
        try:
            result = record_forecast(state, source.folder, source, origin, probe)
        except PermissionError:
            result = dict(status="blocked", reason="vrain_session")
            if attempt == 0:
                from scripts.track_gfs_window_issue import refresh_authorized_session
                try:
                    refresh_authorized_session()
                except (OSError, ValueError, RuntimeError) as error:
                    result["renewal_error"] = type(error).__name__
        except (requests.RequestException, ValueError, KeyError, OSError) as error:
            status = error.response.status_code if isinstance(error, requests.HTTPError) and error.response is not None else None
            result = dict(status="failed", reason="hourly_source_or_inference_error", error_type=type(error).__name__,
                          http_status=status)
        finally:
            source.close()
        attempts.append(dict(started_utc=started.isoformat(), finished_utc=utcnow().isoformat(), **result))
        if result["status"] in ("recorded", "checked") or result.get("http_status") == 429:
            break
        if attempt < 2 and not probe and utcnow() + timedelta(minutes=2) < deadline:
            sleep(120)
        else:
            break
    return dict(**result, attempts=attempts)


def notify(state, report, at):
    if report["status"] in ("recorded", "already_recorded", "checked"):
        return
    if report["status"] not in ("blocked", "failed", "skipped"):
        return
    try:
        AdminAlerts(state.parent / "admin_alerts.sqlite").add(
            "hourly_nowcast", at, "Chưa ghi được lượt dự báo 1–6 giờ",
            f"Lượt {at.astimezone(timezone(timedelta(hours=7))):%Hh %d/%m} · "
            f"{report.get('reason', 'hourly_job_error')}.",
            "Xem độ trễ và số trạm đủ 24 giờ trong mục Dự báo theo giờ.")
    except (OSError, sqlite3.Error) as error:
        logging.warning("Cannot save hourly admin notification: %s", type(error).__name__)


def run(state, probe=False):
    state.mkdir(parents=True, exist_ok=True)
    started = utcnow()
    origin = hour_at(started)
    with process_lock(state / "jobs.lock"):
        try:
            forecast = run_forecast(state, origin, probe)
        except Exception as error:
            forecast = dict(status="failed", reason="hourly_job_error", error_type=type(error).__name__)
        report = dict(issue_utc=origin.isoformat(), started_utc=started.isoformat(), **forecast)
        if not probe:
            if forecast["status"] in ("recorded", "already_recorded"):
                try:
                    if m5 := record_m5(state, origin):
                        report["m5_vrain"] = m5
                except (OSError, ValueError, KeyError, RuntimeError, ImportError, TypeError) as error:
                    report["m5_vrain"] = dict(status="failed", error=type(error).__name__)
            # No truth is loaded into a forecast. A verification problem can be retried
            # without changing the result of the issue we have just saved.
            source = Observations(fresh_attempt(state, origin))
            try:
                report["verified_issues"] = verify_due(state, source, utcnow())
            except (requests.RequestException, ValueError, OSError, KeyError) as error:
                report["verification_error"] = type(error).__name__
            finally:
                source.close()
            notify(state, report, origin)
        report["finished_utc"] = utcnow().isoformat()
        write_json(state / ("probe.json" if probe else "latest.json"), report)
        if not probe:
            write_json(state / "history" / f"{started:%Y%m%dT%H%M%S%fZ}.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", action="store_true", help="Run CPU inference without saving an issuance")
    args = parser.parse_args()
    torch.set_num_threads(4)
    report = run(HOURLY, args.probe)
    if sys.stdout:
        print(report, flush=True)
    return int(report["status"] == "failed")


if __name__ == "__main__":
    sys.exit(main())
