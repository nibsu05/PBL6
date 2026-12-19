"""M5-Vrain inference on one or more QC'ed Vrain snapshots, with no ERA5 input."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "data/operational/m5_vrain_2026_12_19/bundle"
LEADS = (1, 3, 6)


def sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def inputs(matrix, origin, group):
    """One cluster, in the exact order used by the learned station embeddings."""
    t = pd.Timestamp(origin)
    if t.tzinfo is None or t != t.floor("h"):
        raise ValueError("Expected an exact hour with a timezone")
    if not isinstance(matrix.index, pd.DatetimeIndex) or matrix.index.tz is None:
        raise ValueError("Missing gauge timezone")
    if not matrix.index.is_unique or not matrix.columns.is_unique:
        raise ValueError("Duplicate gauge or timestamp")
    times = pd.date_range(end=t.tz_convert("UTC"), periods=13, freq="h")
    rain = matrix.reindex(index=times, columns=group["stations"]).to_numpy(dtype="f4")
    if not np.isfinite(rain).all() or (rain < 0).any():
        return None
    months = times[1:].tz_convert("Asia/Ho_Chi_Minh").month.to_numpy("f4")
    raw = np.stack((rain[1:], np.diff(rain, axis=0), np.broadcast_to(months[:, None], rain[1:].shape)), axis=-1)
    x = (raw - np.array(group["mean"], dtype="f4")) / np.array(group["std"], dtype="f4")
    if not np.isfinite(x).all():
        raise ValueError("Nonfinite M5-Vrain input")
    return x.transpose(1, 0, 2).copy()


class Predictor:
    def __init__(self, folder=MODEL_DIR):
        manifest = folder / "manifest.json"
        self.version = sha256(manifest)
        info = json.loads(manifest.read_bytes())
        if (info["name"] != "M5-Vrain" or info["leads"] != list(LEADS)
                or info["features"] != ["rain_mm", "delta_rain", "month"]):
            raise ValueError("Unexpected M5-Vrain model contract")
        self.groups = info["groups"]
        roster = [sid for g in self.groups.values() for sid in g["stations"]]
        if len(self.groups) != 8 or len(set(roster)) != len(roster) or len(roster) != 56:
            raise ValueError("Invalid M5-Vrain roster")
        self.models = {}
        for name, group in self.groups.items():
            path = folder / f"{name}.pt"
            if sha256(path) != group["sha256"]:
                raise ValueError("Inconsistent model bundle")
            self.models[name] = torch.jit.load(str(path), map_location="cpu").eval()

    @torch.inference_mode()
    def predict(self, matrix, origin):
        by_station, missing = {}, []
        for name, group in self.groups.items():
            x = inputs(matrix, origin, group)
            if x is None:
                missing.append(name)
                continue
            y = self.models[name](torch.from_numpy(x[None]))[0].numpy()
            if y.shape != (len(x), len(LEADS)) or not np.isfinite(y).all() or y.min() < 0:
                raise ValueError("Invalid M5-Vrain prediction")
            for sid, values in zip(group["stations"], y):
                by_station[sid] = [round(float(value), 3) for value in values]
        return dict(name="M5-Vrain", leads=list(LEADS), version=self.version,
                    missing_clusters=missing, by_station=by_station)


def snapshot(folder):
    index = json.loads((folder / "issuance.json").read_bytes())
    inputs_path = folder / "inputs_private.parquet"
    if index["status"] != "recorded" or index["source"] != "modern" or sha256(inputs_path) != index["input_sha256"]:
        raise ValueError("Invalid hourly Vrain snapshot")
    matrix = pd.read_parquet(inputs_path).pivot(index="period_end_utc", columns="station_id", values="rain_mm")
    return index, matrix


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Replay one stored issue without changing the hourly archive.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    torch.set_num_threads(2)
    index, matrix = snapshot(args.folder)
    result = Predictor().predict(matrix, index["issue_utc"])
    result.update(mode="historical_replay", issue_utc=index["issue_utc"], input_sha256=index["input_sha256"])
    with args.out.open("x", encoding="utf8") as stream:
        json.dump(result, stream, indent=2)
    print("M5-Vrain replay", index["issue_utc"], len(result["by_station"]), "of 56 stations")
