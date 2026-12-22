"""Offline 2 x 2 pilot. Does the frozen nowcast partition help daily amounts?

Reads historical snapshots. Writes aggregate diagnostics only. No production
model, input archive, threshold, notification or website is updated.
"""
import argparse
from pathlib import Path
import sys

import lightgbm as lgb
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.gfs_daily_evaluation import block_draw_counts
from src.gfs_window import (
    FEATURES, PUBLIC, SEEDS, SOURCE, SOURCE_SHA, VRAIN, fit_mask, load_frame,
    macro_rmse, read_json, save_csv, sha, write_json,
)
from src.gfs_window_models import fit_mean

REPORT = ROOT / "reports/gfs_cluster_pilot_2026_12_22"
GROUPS = ROOT / "data/operational/regional_5seed_2026_12_18/protocol.json"
GAUGES = VRAIN / "rain_channels.npz"
LOCK = PUBLIC / "selection.json"
EXPECTED = {
    SOURCE: SOURCE_SHA,
    GAUGES: "c49d71a0ff510c89b77f239da2fb82e1745cf8800a3d668287e2069411472f17",
    GROUPS: "e2206b73a2c56085ba0ea0d6e733e46f793e25ce9dcb69752ac52eb7e1ae3a83",
    LOCK: "fc3791b2a0ed2b5730d502b894b0a8f9c105a27e247990bd99073f15441802e1",
}
RUN_SEEDS = (*SEEDS, 7, 42)
DRAWS, BLOCK = 10000, 14
WINDOWS = (1, 6, 24)
EXTRA = [f"other_{stat}_{k}h" for k in WINDOWS for stat in ("mean", "max")]
CASES = {"G": (False, False), "L": (True, False),
         "GN": (False, True), "LN": (True, True)}
PAIRS = [("L", "G"), ("GN", "G"), ("LN", "G"), ("LN", "L"), ("LN", "GN")]
PERIODS = {"legacy2025": "calibration2025", "modern2026": "retrospective2026"}


def other_members(totals, groups):
    """Leave out the target. Missing windows never contribute as zero."""
    means = np.full(totals.shape, np.nan)
    peaks = means.copy()
    for g in np.unique(groups):
        members = np.flatnonzero(groups == g)
        for i in members:
            x = totals[:, members[members != i]]
            n = np.isfinite(x).sum(axis=1)
            ok = n > 0
            means[ok, i] = np.nansum(x[ok], axis=1) / n[ok]
            peaks[ok, i] = np.nanmax(x[ok], axis=1)
    return means, peaks


def add_context(frame, mapping):
    """Index raw rain by issue and gauge channel, independent of target availability."""
    ids = pd.Index(sorted(mapping))
    groups = np.array([mapping[s] for s in ids])
    channels = frame.gauge_namespace.map({"legacy": 0, "modern": 1})
    if channels.isna().any() or not (frame.issue_utc.dt.hour == 12).all():
        raise ValueError("Unexpected channel or 19:00 local issue time")
    cutoff = frame.issue_utc - pd.Timedelta(hours=1)
    if not (frame.observation_cutoff_utc == cutoff).all():
        raise ValueError("Gauge cutoff is not 18:00 local")
    if not ((frame.issue_utc - frame.gfs_init_utc) == pd.Timedelta(hours=12)).all():
        raise ValueError("Unexpected GFS cycle")
    with np.load(GAUGES, allow_pickle=False) as z:
        days = pd.DatetimeIndex(z["marked_day"])
        if not (days.diff()[1:] == pd.Timedelta(days=1)).all():
            raise ValueError("Missing marked day")
        positions = pd.Index(z["station_ids"]).get_indexer(ids)
        if positions.min() < 0:
            raise ValueError("Station missing from source")
        valid = z["valid"] & ~z["conflict"][None, ...]
        # Each marked day ends at 19:00 VN, so position 22 ends at 18:00.
        # Do not inspect a neighbour's completed daily sum or target-period QC.
        rain = np.where(valid, z["raw"], np.nan)[..., positions].reshape(2, -1, len(ids))
    day = days.get_indexer(cutoff.dt.tz_convert("Asia/Ho_Chi_Minh").dt.tz_localize(None).dt.normalize())
    if day.min() < 1:
        raise ValueError("Insufficient lookback")
    keys = np.column_stack((channels.to_numpy(), day))
    unique, ix = np.unique(keys, axis=0, return_inverse=True)
    rows = (ix.reshape(-1), ids.get_indexer(frame.station_id))
    for k in WINDOWS:
        end = unique[:, 1, None] * 24 + 22
        index = end - np.arange(k)[::-1]
        totals = rain[unique[:, 0, None], index, :].sum(axis=1)
        # Check channel, station, day, time offset and QC against every original field.
        np.testing.assert_allclose(totals[rows], frame[f"rain_recent{k}h_mm"], atol=1e-5, rtol=1e-6)
        means, peaks = other_members(totals.astype(float), groups)
        frame[f"other_mean_{k}h"] = means[rows]
        frame[f"other_max_{k}h"] = peaks[rows]


def load_common():
    for path, expected in EXPECTED.items():
        if sha(path) != expected:
            raise ValueError(f"Frozen input changed: {path.name}")
    clusters = read_json(GROUPS)["clusters"]
    mapping = {sid: label for label, group in clusters.items() for sid in group["stations"]}
    if (len(mapping) != 56 or len(clusters) != 8 or
            sum(len(g["stations"]) for g in clusters.values()) != len(mapping)):
        raise ValueError("Expected one fixed group per station")
    raw = load_frame()
    if set(raw.station_id) - set(mapping) != {"ST015"} or not set(mapping) <= set(raw.station_id):
        raise ValueError("Unexpected cohort")
    keep = raw.station_id.isin(mapping)
    keep &= ~raw.role.eq("retrospective2026") | raw.gauge_namespace.eq("modern")
    f = raw.loc[keep].copy().reset_index(drop=True)
    f["group"] = f.station_id.map(mapping)
    if f.duplicated(["station_id", "issue_utc", "horizon"]).any():
        raise ValueError("Duplicate evaluation keys")
    hours = (f.target_end_utc - f.issue_utc) / pd.Timedelta(hours=1)
    if not ((hours == 24 * f.horizon) & (f.target_end_utc - f.target_start_utc == pd.Timedelta(days=1))).all():
        raise ValueError("Target is not a separate 24 h period")
    add_context(f, mapping)
    return f


def train_predict(f, h, selection, cases=CASES):
    train = fit_mask(f, "long")
    test = ~train
    if not f.loc[test, "role"].isin(PERIODS.values()).all():
        raise ValueError("Unexpected out-of-training data")
    if f.loc[train, "target_end_utc"].max() >= f.loc[test, "issue_utc"].min():
        raise ValueError("Time overlap")
    pred = {}
    for name, (local, context) in cases.items():
        cols = list(FEATURES["N3"]) + (EXTRA if context else [])
        output = np.full((len(f), len(RUN_SEEDS)), np.nan)
        folds = list(f.groupby("group").indices.values()) if local else [np.arange(len(f))]
        for indices in folds:
            sub = f.iloc[indices]
            use = train[indices]
            x = sub.loc[~use, cols]
            for j, seed in enumerate(RUN_SEEDS):
                model = fit_mean(sub, cols, use, None, "tweedie", selection["candidate"],
                                 seed, selection["trees"][str(h)])
                output[indices[~use], j] = np.maximum(model.predict(x), 0.)
        if not np.isfinite(output[test]).all() or np.isfinite(output[train]).any():
            raise ValueError("Incomplete or in-sample predictions")
        pred[name] = output
        print(f"D{h} {name}: {len(folds) * len(RUN_SEEDS)} fits complete", flush=True)
    return pred


def evaluate(f, predictions, h, period, role):
    mask = f.role.eq(role).to_numpy()
    sub = f.loc[mask]
    y = sub.y_mm.to_numpy(float)
    stations = sub.station_id.to_numpy()
    dates = pd.date_range(sub.issue_utc.min(), sub.issue_utc.max(), freq="D")
    ids = sorted(sub.station_id.unique())
    if len(ids) != 56:
        raise ValueError("Absent evaluation station")
    counts = block_draw_counts(len(dates), draws=DRAWS, block=BLOCK, seed=1701)
    keys = dict(period=period, horizon=h)
    results, contrasts, seeds = [], [], []
    draws, scores, seed_scores, station_scores = {}, {}, {}, {}
    for name, array in predictions.items():
        individual = array[mask]
        mean = individual.mean(axis=1)
        se = (mean - y) ** 2
        matrix = sub[["issue_utc", "station_id"]].assign(se=se).pivot(
            index="issue_utc", columns="station_id", values="se"
        ).reindex(index=dates, columns=ids).to_numpy()
        den = counts @ np.isfinite(matrix).astype(float)
        if (den == 0).any():
            raise ValueError("A time resample lost a station")
        draws[name] = np.sqrt((counts @ np.nan_to_num(matrix)) / den).mean(axis=1)
        station_scores[name] = np.sqrt(np.nanmean(matrix, axis=0))
        scores[name] = macro_rmse(y, mean, stations)
        np.testing.assert_allclose(station_scores[name].mean(), scores[name])
        seed_scores[name] = np.array([macro_rmse(y, v, stations) for v in individual.T])
        for seed, value in zip(RUN_SEEDS, seed_scores[name]):
            seeds.append(dict(**keys, case=name, seed=seed, macro_rmse=value))
        heavy = y >= 50
        results.append(dict(
            **keys, case=name, stations=len(ids), rows=len(sub), issue_dates=sub.issue_utc.nunique(),
            first_issue=str(dates.min()), last_issue=str(dates.max()), macro_rmse=scores[name],
            heavy_rows=int(heavy.sum()), heavy_mae_pooled=np.abs(mean[heavy] - y[heavy]).mean(),
            heavy_bias_pooled=(mean[heavy] - y[heavy]).mean(),
            rows_missing_any_neighbor_feature=int(sub[EXTRA].isna().any(axis=1).sum()),
        ))
    # One family per year. The 2025 run is descriptive, not a second blind test.
    tail = .025 / (len(PAIRS) * 3)
    for candidate, baseline in PAIRS:
        delta = draws[candidate] - draws[baseline]
        lo, hi = np.quantile(delta, [tail, 1 - tail])
        contrasts.append(dict(
            **keys, candidate=candidate, baseline=baseline,
            delta_rmse=scores[candidate] - scores[baseline],
            simultaneous_low=lo, simultaneous_high=hi,
            seeds_lower=int((seed_scores[candidate] < seed_scores[baseline]).sum()),
            stations_lower=int((station_scores[candidate] < station_scores[baseline]).sum()),
        ))
    return results, contrasts, seeds


def check_partition():
    """Post-hoc D3 control: 20 same-size partitions, no neighbour features."""
    f = load_common()
    f = f.loc[f.horizon.eq(3)].reset_index(drop=True)
    config = read_json(LOCK)
    membership = f.groupby("station_id", sort=True).group.first()
    rng = np.random.default_rng(22122026)
    rows = []
    for trial in range(21):
        labels = membership if trial == 0 else pd.Series(
            rng.permutation(membership.to_numpy()), index=membership.index
        )
        f["group"] = f.station_id.map(labels)
        pred = train_predict(f, 3, config, {"L": CASES["L"]})["L"]
        for period, role in PERIODS.items():
            use = f.role.eq(role).to_numpy()
            part = f.loc[use]
            score = macro_rmse(part.y_mm, pred[use].mean(axis=1), part.station_id)
            rows.append(dict(period=period, horizon=3, shuffle_seed=22122026,
                             trial=trial, partition="fixed" if trial == 0 else "shuffled",
                             macro_rmse=score))
        print(f"D3 partition {trial}/20 complete", flush=True)
    save_csv(pd.DataFrame(rows), REPORT / "partition_check_d3.csv")


def month_sensitivity(f, predictions):
    """Post-hoc D3 stability when one calendar month of issue dates is omitted."""
    rows = []
    issued = f.issue_utc.dt.tz_convert("Asia/Ho_Chi_Minh").dt.strftime("%Y-%m")
    for period, role in PERIODS.items():
        available = f.role.eq(role)
        for month in sorted(issued[available].unique()):
            mask = (available & issued.ne(month)).to_numpy()
            sub = f.loc[mask]
            if sub.station_id.nunique() != 56:
                raise ValueError("Dropping one month changed the station cohort")
            score = {k: macro_rmse(sub.y_mm, predictions[k][mask].mean(axis=1), sub.station_id)
                     for k in ("L", "G")}
            rows.append(dict(period=period, horizon=3, omitted_issue_month=month, rows=len(sub),
                             global_rmse=score["G"], local_rmse=score["L"],
                             delta_rmse=score["L"] - score["G"]))
    return rows


def main():
    f = load_common()
    config = read_json(LOCK)
    rows, contrasts, seeds, sizes = [], [], [], []
    for h in (1, 2, 3):
        data = f[f.horizon.eq(h)].reset_index(drop=True)
        train = data.loc[fit_mask(data, "long")]
        for group, part in train.groupby("group"):
            sizes.append(dict(horizon=h, group=group, stations=part.station_id.nunique(),
                              rows=len(part), heavy_rows=int((part.y_mm >= 50).sum())))
        pred = train_predict(data, h, config)
        if h == 3:
            sensitivity = month_sensitivity(data, pred)
        for period, role in PERIODS.items():
            result, paired, single = evaluate(data, pred, h, period, role)
            rows.extend(result)
            contrasts.extend(paired)
            seeds.extend(single)
    for name, values in (("metrics", rows), ("contrasts", contrasts),
                         ("seeds", seeds), ("train_support", sizes),
                         ("month_sensitivity_d3", sensitivity)):
        save_csv(pd.DataFrame(values), REPORT / (name + ".csv"))
    write_json(REPORT / "protocol.json", dict(
        purpose="descriptive retrospective daily amount pilot, no production changes",
        inputs={str(p.relative_to(ROOT).as_posix()): digest for p, digest in EXPECTED.items()},
        versions=dict(lightgbm=lgb.__version__, numpy=np.__version__, pandas=pd.__version__),
        training="2021-2024", periods=PERIODS, seeds=list(RUN_SEEDS),
        candidate=config["candidate"], trees=config["trees"], loss="Tweedie p=1.5",
        main_features=FEATURES["N3"], neighbor_features=EXTRA,
        cases={k:dict(split_by_cluster=v[0], include_other_gauges=v[1]) for k,v in CASES.items()},
        station_count=56, group_count=8, pairs=PAIRS, metric="mean of station RMSEs after seed averaging",
        bootstrap=dict(block_days=BLOCK, draws=DRAWS, seed=1701, family_size=3*len(PAIRS),
                       family="all horizons and comparisons within each period", confidence=.95),
    ))
    print(pd.DataFrame(rows).pivot(index=["period","horizon"], columns="case", values="macro_rmse"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-partition", action="store_true",
                        help="Run only the follow-up check on D3")
    args = parser.parse_args()
    with threadpool_limits(limits=1, user_api="blas"):
        if args.check_partition:
            check_partition()
        else:
            main()
