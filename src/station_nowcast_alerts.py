"""Probability of hourly station rainfall reaching a fixed depth."""

import json
from pathlib import Path

import lightgbm as lgb
import numpy as np

from src import station_nowcast as ns


REPORT = ns.ROOT / "reports/station_nowcast_alerts_2026_11_24"
ARTIFACTS = ns.ROOT / "data/operational" / REPORT.name
PROTOCOL = REPORT / "protocol.json"
METHODS = ("persistence_5mm", "amount_5mm", "amount_budget", "probability_budget")


def model_path(root, lead):
    return root / f"LightGBM_event_h{lead}.txt"


def budget_cutoff(scores, count):
    """Use inclusive thresholds without exceeding the calibration budget."""
    scores = np.asarray(scores, dtype=np.float64)
    if not 0 <= count <= len(scores) or not len(scores) or not np.isfinite(scores).all():
        raise ValueError("Invalid calibration scores or alert budget")
    if count == 0:
        return float(np.nextafter(scores.max(), np.inf))
    cutoff = np.partition(scores, len(scores) - count)[len(scores) - count]
    if np.count_nonzero(scores >= cutoff) > count:
        cutoff = np.nextafter(cutoff, np.inf)
    return float(cutoff)


def decisions(amount, persistence, probability, policy):
    limit = policy["rain_threshold_mm"]
    return dict(zip(METHODS, (
        persistence >= limit,
        amount >= limit,
        amount >= np.asarray(policy["amount_cutoffs"], dtype=np.float64),
        probability >= np.asarray(policy["probability_cutoffs"], dtype=np.float64),
    )))


def counts(observed, alerts):
    return (int(np.count_nonzero(observed & alerts)),
            int(np.count_nonzero(observed & ~alerts)),
            int(np.count_nonzero(~observed & alerts)))


def event_metrics(n, hits, misses, false_alarms):
    return dict(n=n, observed_events=hits + misses, alerts=hits + false_alarms,
                hits=hits, misses=misses, false_alarms=false_alarms,
                alerts_per_1000=1000 * (hits + false_alarms) / n if n else None,
                POD=hits / (hits + misses) if hits + misses else None,
                FAR=false_alarms / (hits + false_alarms) if hits + false_alarms else None,
                CSI=hits / (hits + misses + false_alarms) if hits + misses + false_alarms else None)


def score(y, amount, persistence, probability, policy):
    valid = np.isfinite(y)
    observed = y >= policy["rain_threshold_mm"]
    return [dict(lead_hour=lead, method=method,
                 **event_metrics(int(v.sum()), *counts(observed[v, j], flags[v, j])))
            for method, flags in decisions(amount, persistence, probability, policy).items()
            for j, lead in enumerate(ns.LEADS) if (v := valid[:, j]).any()]


def read_policy(root=ARTIFACTS):
    path = root / "fit_manifest.json"
    policy = json.loads(path.read_text(encoding="utf-8"))
    if (policy["protocol_sha256"] != ns.sha256(PROTOCOL)
            or policy["amount_manifest_sha256"] != ns.sha256(ns.PRIVATE / "fit_manifest.json")
            or policy["scoring_code_sha256"] != ns.sha256(Path(__file__))):
        raise ValueError("Alert policy does not match the locked protocol, scoring code or amount models")
    return policy


def predict(features, policy, root=ARTIFACTS, threads=4):
    columns = []
    for lead in ns.LEADS:
        path = model_path(root, lead)
        if ns.sha256(path) != policy["models"][path.name]:
            raise ValueError("Alert model digest differs from the fitted bundle")
        columns.append(lgb.Booster(model_file=str(path)).predict(features, num_threads=threads))
    result = np.column_stack(columns).astype(np.float32)
    if not np.isfinite(result).all() or (result < 0).any() or (result > 1).any():
        raise ValueError("Invalid event probability")
    return result
