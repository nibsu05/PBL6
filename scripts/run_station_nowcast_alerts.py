"""Fit the alarm-budget experiment on train/cal and score archived paired weeks."""

import json
from pathlib import Path
import sys

import lightgbm as lgb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.evaluate_station_nowcast import block_sums, rain_tree_forecasts, read_fit
from src import station_nowcast as ns, station_nowcast_alerts as alerts
from src.vrain_download import process_lock


def inputs(samples, indexes):
    return ns.rain_tree_features(samples.x, indexes, samples.station_index)


def fit(root, roster, design):
    original = ns.PROTOCOL["rain_lightgbm"]
    limit = design["rain_threshold_mm"]
    pack = ns.read_samples(ns.SOURCE, ("train", "cal"), stations=roster)
    train, cal = (pack.origins[k] for k in ("train", "cal"))
    x_train, x_cal = inputs(pack, train), inputs(pack, cal)
    persistence = pack.x[cal, ns.ALL.index("rain_mm")]
    budget = int(np.count_nonzero(persistence >= limit))
    amount = rain_tree_forecasts(ns.PRIVATE, pack.x, cal, pack.station_index)
    y_cal = pack.y[cal]
    models, iterations, probabilities = {}, [], []
    params = dict(objective="binary", metric="binary_logloss", learning_rate=0.07,
                  num_leaves=original["num_leaves"], min_data_in_leaf=original["min_data_in_leaf"],
                  max_bin=63, seed=original["seed"], num_threads=8, verbosity=-1,
                  deterministic=True, force_col_wise=True)
    for j, lead in enumerate(ns.LEADS):
        model = lgb.train(
            params,
            lgb.Dataset(x_train, label=pack.y[train, j] >= limit, categorical_feature=[x_train.shape[1] - 1]),
            num_boost_round=original["num_boost_round"],
            valid_sets=[lgb.Dataset(x_cal, label=y_cal[:, j] >= limit)],
            callbacks=[lgb.early_stopping(original["early_stopping_rounds"], verbose=False)],
        )
        path = alerts.model_path(root, lead)
        model.save_model(str(path), num_iteration=model.best_iteration)
        models[path.name] = ns.sha256(path)
        iterations.append(model.best_iteration)
        probabilities.append(model.predict(x_cal, num_threads=8).astype(np.float32))
        print(f"h{lead}: {model.best_iteration} trees", flush=True)

    probability = np.column_stack(probabilities)
    policy = dict(
        protocol_sha256=ns.sha256(alerts.PROTOCOL), scoring_code_sha256=ns.sha256(Path(alerts.__file__)),
        training_code_sha256=ns.sha256(Path(__file__)), dataset_sha256=ns.PROTOCOL["dataset_sha256"],
        amount_manifest_sha256=ns.sha256(ns.PRIVATE / "fit_manifest.json"),
        rain_threshold_mm=limit, n_train=len(train), n_cal=len(cal), cal_budget=budget,
        amount_cutoffs=[alerts.budget_cutoff(amount[:, j], budget) for j in range(ns.HORIZON)],
        probability_cutoffs=[alerts.budget_cutoff(probability[:, j], budget) for j in range(ns.HORIZON)],
        climatology=(pack.y[train] >= limit).mean(axis=0).tolist(), model_trees=iterations, models=models,
    )
    cal_scores = alerts.score(y_cal, amount, np.repeat(persistence[:, None], ns.HORIZON, axis=1), probability, policy)
    ns.write_json(root / "fit_manifest.json", policy)
    return [dict(split="cal_2023", **row) for row in cal_scores]


def primary_interval(frame, y, flags, design):
    policy = design["primary"]
    j = ns.LEADS.index(policy["lead_hour"])
    dates = frame.issue_time_utc.dt.tz_convert(ns.ZONE).dt.tz_localize(None).to_numpy().astype("datetime64[D]")
    day = (dates - dates.min()).astype(int)
    observed = y[:, j] >= design["rain_threshold_mm"]
    deltas = (flags[policy["candidate"]][:, j].astype(int) - flags[policy["reference"]][:, j]) * observed
    count = int(day.max()) + 1
    daily = np.column_stack([np.bincount(day, weights=values, minlength=count) for values in (deltas, observed)])
    block = policy["block_days"]
    rng = np.random.default_rng(policy["seed"])
    starts = rng.integers(count, size=(policy["draws"], (count + block - 1) // block))
    totals = block_sums(daily, block, starts)
    diffs = totals[totals[:, 1] > 0, 0] / totals[totals[:, 1] > 0, 1]
    return dict(lead_hour=policy["lead_hour"], delta_POD=float(deltas.sum() / observed.sum()),
                ci95_low=float(np.quantile(diffs, .025)), ci95_high=float(np.quantile(diffs, .975)),
                block_days=block, draws=len(diffs))


def evaluate(root, roster, design, policy, role):
    columns = [f"{stem}_h{h}" for stem in ("obs", "LightGBM_R", "Persistence") for h in ns.LEADS]
    frame = pd.read_parquet(ns.PRIVATE / f"predictions_{role}.parquet",
                            columns=["station_id", "issue_time_utc", *columns])
    pack = ns.read_samples(ns.SOURCE, (role,), stations=roster)
    idx = pack.origins[role]
    keys = pd.DataFrame({"station_id": pack.ids(idx), "issue_time_utc": pd.to_datetime(pack.times[idx], utc=True),
                         "_position": np.arange(len(idx))})
    rows = frame.merge(keys, how="left", on=["station_id", "issue_time_utc"], validate="one_to_one", sort=False)
    if len(rows) != len(idx) or rows._position.isna().any():
        raise ValueError("Evaluation differs from the locked station-hour keys")
    idx = idx[rows._position.to_numpy()]
    y, amount, persistence = (rows[[f"{stem}_h{h}" for h in ns.LEADS]].to_numpy("float32")
                              for stem in ("obs", "LightGBM_R", "Persistence"))
    if not np.array_equal(y, pack.y[idx]):
        raise ValueError("Evaluation labels differ from the locked forecast archive")
    probability = alerts.predict(inputs(pack, idx), policy, root, threads=8)
    flags = alerts.decisions(amount, persistence, probability, policy)
    result = alerts.score(y, amount, persistence, probability, policy)
    actual = y >= policy["rain_threshold_mm"]
    brier = ((probability - actual) ** 2).mean(axis=0)
    climate = ((np.asarray(policy["climatology"]) - actual) ** 2).mean(axis=0)
    for row in result:
        if row["method"] == "probability_budget":
            j = ns.LEADS.index(row["lead_hour"])
            row.update(Brier=float(brier[j]), BSS=float(1 - brier[j] / climate[j]))
    return [dict(split=role, **row) for row in result], primary_interval(rows, y, flags, design)


def main():
    root = alerts.ARTIFACTS
    root.mkdir(parents=True, exist_ok=True)
    design = json.loads(alerts.PROTOCOL.read_text(encoding="utf-8"))
    with process_lock(root / "experiment.lock"):
        _, transform = read_fit(ns.PRIVATE)
        if ns.sha256(ns.SOURCE) != ns.PROTOCOL["dataset_sha256"]:
            raise ValueError("Alert trial requires the registered hourly release")
        if not (root / "fit_manifest.json").is_file():
            train_scores = fit(root, transform["roster"], design)
            pd.DataFrame(train_scores).to_csv(root / "validation.csv", index=False)
        policy = alerts.read_policy()
        results, intervals = [], []
        for role in ("dev", "reserved2025"):
            rows, interval = evaluate(root, transform["roster"], design, policy, role)
            results.extend(rows)
            intervals.append(dict(split=role, **interval))
            print(f"Scored {role} on {rows[0]['n']:,} aligned windows", flush=True)
        pd.DataFrame(results).to_csv(alerts.REPORT / "event_metrics.csv", index=False)
        pd.DataFrame(intervals).to_csv(alerts.REPORT / "paired_pod_h6.csv", index=False)
        print(f"Validation budget {policy['cal_budget']}/{policy['n_cal']} station-hours", flush=True)


if __name__ == "__main__":
    main()
