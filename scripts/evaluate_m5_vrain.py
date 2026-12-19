"""Pair M5-Vrain with the original regional experiment. Retrospective only."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn

import train_m5_vrain as fit
from evaluate_regional_5seed import blocks, metrics, frame, BASE
from predict_m5_vrain import inputs, Predictor, snapshot, LEADS
from prepare_regional_5seed import digest, save

SOURCE, OUT = fit.SOURCE, fit.OUT
REPORT = fit.ROOT / "reports" / OUT.name
SG = OUT.parent / "gauge_neighbors_2026_12_19"
ARCHIVE = OUT.parent / "station_map_web/hourly/issuances"
SPLITS = {"dev": 2024, "reserved2025": 2025}
CONDITIONS = ("cluster_dry", "target_dry_neighbor_wet", "target_wet")


def read(path):
    return json.loads(path.read_bytes())


def verify():
    contract = read(OUT / "protocol.json")
    if contract != dict(**fit.PROTOCOL, source=digest(Path(fit.__file__)),
                        architecture=digest(Path(fit.base.__file__)), torch=str(torch.__version__)):
        raise ValueError("M5-Vrain training protocol changed")
    frozen = read(OUT / "frozen.json")
    if set(frozen) != {f"M5V_{c}_{s}.pt" for c, s in fit.JOBS} or len(frozen) != 40:
        raise ValueError("Incomplete ensemble")
    for name, expected in frozen.items():
        if digest(OUT / name) != expected:
            raise ValueError(name)
    for name, info in fit.base.GROUPS.items():
        if digest(SOURCE / (name + ".npz")) != info["sha256"]:
            raise ValueError(name)


class Ensemble(nn.Module):
    def __init__(self, name, size):
        super().__init__()
        self.register_buffer("ids", torch.arange(size)[None])
        self.models = nn.ModuleList()
        for seed in fit.SEEDS:
            stem = f"M5V_{name}_{seed}"
            state = torch.load(OUT / (stem + ".pt"), map_location="cpu", weights_only=True)
            if state["name"] != stem:
                raise ValueError(stem)
            model = fit.Model(size)
            model.load_state_dict(state["weights"])
            self.models.append(model)

    def forward(self, x):
        return torch.stack([net(x, self.ids) for net in self.models]).mean(0)


def export_model(name, group, ensemble, windows, bundle):
    # The standalone graphs include all five seeds and the local station IDs.
    # Do not require the historical data or any notebooks on the serving path.
    net = ensemble.cpu().eval()
    sample = torch.from_numpy(windows[:1].copy())
    traced = torch.jit.trace(net, sample, check_trace=False)
    path = bundle / (name + ".pt")
    traced.save(str(path))
    check = torch.jit.load(str(path), map_location="cpu").eval()
    with torch.inference_mode():
        for x in (sample, torch.from_numpy(windows[-8:].copy())):
            torch.testing.assert_close(check(x), net(x), rtol=1e-5, atol=1e-5)
    group["sha256"] = digest(path)


def predict_group(name, bundle, device):
    with np.load(SOURCE / (name + ".npz")) as data:
        stations = data["ids"].tolist()
        if stations != fit.PROTOCOL["clusters"][name]:
            raise ValueError(name)
        mean, std = (data[k][fit.COLS] for k in ("mean", "std"))
        group = dict(stations=stations, mean=mean.tolist(), std=std.tolist())
        net = Ensemble(name, len(stations)).eval()
        x = data["x"][:, :, fit.COLS].copy()
        rain = np.round(x[:, :, 0] * std[0] + mean[0], 3)
        times = pd.to_datetime(data["time"], utc=True, unit="ns")
        matrix = pd.DataFrame(rain, columns=stations, index=times)
        blocks_by_role = {}
        for role in SPLITS:
            idx = data[role]
            windows = x[idx[:, None] + np.arange(-11, 1)].transpose(0, 2, 1, 3).copy()
            # Roundtrip the live feature builder, including new months and changes in rain.
            extremes = np.argsort(rain[idx].max(1))[-4:]
            for k in np.r_[0, len(idx)-1, extremes, np.flatnonzero(times[idx].day == 1)[::24]]:
                actual = inputs(matrix, times[idx[k]], group)
                np.testing.assert_allclose(actual, windows[k], rtol=2e-5, atol=1e-5)
            if role == "dev":
                export_model(name, group, net, windows, bundle)
                net.to(device)
            df = frame(name, role)
            wet = rain[idx] >= .1
            df["condition"] = np.where(wet, 2, np.where(wet.any(1, keepdims=True), 1, 0)).ravel()
            with torch.inference_mode():
                for seed, model in zip(fit.SEEDS, net.models):
                    chunks = [model(v.to(device), net.ids).cpu().numpy()
                              for v in torch.from_numpy(windows).split(512)]
                    values = np.concatenate(chunks).reshape(-1, 3)
                    df[[f"M5V_{seed}_h{h}" for h in LEADS]] = values
                # Check CPU inference against the predictions actually used in scoring.
                traced = torch.jit.load(str(bundle / (name + ".pt")), map_location="cpu").eval()
                test = traced(torch.from_numpy(windows[extremes])).numpy()
                expected = np.stack(
                    [df[[f"M5V_{s}_h{h}" for h in LEADS]].to_numpy() for s in fit.SEEDS]).mean(0)
                np.testing.assert_allclose(test, expected.reshape(len(idx), len(stations), 3)[extremes],
                                           rtol=2e-4, atol=1e-4)
            blocks_by_role[role] = df
    return group, blocks_by_role


def match_sg(df, role):
    stations = read(BASE / "scaler.json")["roster"]
    numbers = np.load(SG / f"{role}_R.npy", mmap_mode="r")[:, 30].astype(int)
    hours = np.load(SG / f"{role}_time.npy", mmap_mode="r")[:, 0]
    keys = pd.MultiIndex.from_arrays([numbers, hours])
    query = pd.MultiIndex.from_arrays([df.station_id.map({s:i for i,s in enumerate(stations)}),
                                       pd.DatetimeIndex(df.issue_time_utc).as_unit("ns").asi8])
    j = keys.get_indexer(query)
    if not query.is_unique or (j < 0).any():
        raise ValueError("SG sample mismatch")
    truth = np.load(SG / f"{role}_y.npy", mmap_mode="r")[j]
    for h in LEADS:
        np.testing.assert_allclose(truth[:, h-1], df[f"obs_h{h}"], rtol=0, atol=1e-5)
        df[f"SG_h{h}"] = np.load(SG / "complete" / f"{role}_amount_h{h}.npy")[j]


def score(role, df):
    year = SPLITS[role]
    counts, scores, intervals = [], [], []
    for i, condition in enumerate(CONDITIONS):
        a = df.loc[df.condition == i]
        for h in LEADS:
            for threshold in (.1, 1, 5):
                events = int((a[f"obs_h{h}"] >= threshold).sum())
                counts.append(dict(year=year, condition=condition, h=h, threshold=threshold,
                                   n=len(a), events=events, rate=events/len(a)))
    path = SOURCE / "scores" / role
    cols = ["station_id", "cluster", "issue_time_utc", "paired"]
    old = pd.read_parquet(path / "predictions_private.parquet", columns=cols)
    pd.testing.assert_frame_equal(old[cols[:3]], df[cols[:3]], check_dtype=False)
    df["paired"] = old.paired
    df.to_parquet(OUT / (role + "_private.parquet"), index=False)
    a = df.loc[old.paired].copy()
    if len(a) != {2024:416485, 2025:440035}[year]:
        raise ValueError("Unexpected evaluation cohort")
    if year == 2025:
        match_sg(a, role)
    day, pools = blocks(a)
    for h in LEADS:
        fields = [f"obs_h{h}", f"LightGBM_R_h{h}", f"Persistence_h{h}"] + [f"M5_{s}_h{h}" for s in fit.SEEDS]
        ref = pd.read_parquet(path / "predictions_private.parquet", columns=fields).loc[a.index]
        y = a[fields[0]].to_numpy("f8")
        np.testing.assert_allclose(y, ref[fields[0]], rtol=0, atol=1e-5)
        pred = {"M5-Vrain": a[[f"M5V_{s}_h{h}" for s in fit.SEEDS]].to_numpy("f8").mean(1),
                "M5-E0": ref[fields[3:]].to_numpy("f8").mean(1),
                "LightGBM_R": ref[fields[1]].to_numpy("f8"), "Persistence": ref[fields[2]].to_numpy("f8")}
        if year == 2025:
            pred["SG"] = a[f"SG_h{h}"].to_numpy("f8")
        for name, values in pred.items():
            for mask, condition in [(slice(None), "all")] + [(a.condition.to_numpy()==i, k)
                                                              for i,k in enumerate(CONDITIONS)]:
                scores.append(dict(year=year, condition=condition, h=h, model=name, **metrics(y[mask],values[mask])))
        for threshold in (1, 5):
            sims = {}
            for name, values in pred.items():
                event, alert = y >= threshold, values >= threshold
                by_day = np.stack([np.bincount(day, weights=v) for v in (event & alert, event | alert)], axis=1)
                for size, pool in pools.items():
                    hits, union = (pool @ by_day).T
                    sims[name, size] = hits / union
            for other in list(pred)[1:]:
                for size in pools:
                    lo,hi = np.quantile(sims["M5-Vrain",size]-sims[other,size], [.025,.975])
                    intervals.append(dict(year=year,h=h,threshold=threshold,other=other,days=size,low=lo,high=hi))
    return dict(occurrence=counts, scores=scores, csi_differences=intervals)


def replay(bundle):
    predictor = Predictor(bundle)
    issues, rows = [], []
    for folder in sorted(ARCHIVE.glob("*")):
        if not (folder / "verification_private.json").exists():
            continue
        index, matrix = snapshot(folder)
        t = pd.Timestamp(index["issue_utc"])
        if t >= pd.Timestamp("2026-12-19T00:00:00+07:00"):
            continue
        f, v = read(folder / "forecast_private.json"), read(folder / "verification_private.json")
        if not (index["forecast_sha256"] == v["forecast_sha256"] == digest(folder/"forecast_private.json")
                and f["issue_time"] == index["issue_utc"] == v["issue_utc"]
                and t <= pd.Timestamp(index["received_utc"]) <= pd.Timestamp(index["recorded_utc"])
                < t + pd.Timedelta(minutes=15) and pd.Timestamp(v["verified_utc"]) >= t + pd.Timedelta(hours=6)):
            raise ValueError("Forecast verification mismatch")
        result = predictor.predict(matrix, t)
        issues.append(len(result["by_station"]))
        for sid, p in result["by_station"].items():
            truth = np.array(v["by_station"][sid], dtype=float)
            if not np.isfinite(truth).all():
                continue
            for h, amount in zip(LEADS, p):
                rows.append((h, truth[h-1], amount, f["by_station"][sid]["forecasts"]["LightGBM_R"][h-1]))
    data = pd.DataFrame(rows, columns=["h", "obs", "M5-Vrain", "LightGBM_R"])
    result = []
    for h, a in data.groupby("h"):
        for name in ("M5-Vrain", "LightGBM_R"):
            result.append(dict(h=h, model=name, issues=len(issues), available=sum(issues), possible=56*len(issues),
                               **metrics(a.obs.to_numpy(), a[name].to_numpy())))
    return result


def main():
    verify()
    REPORT.mkdir(exist_ok=True, parents=True)
    bundle = OUT / "bundle"
    bundle.mkdir(exist_ok=True)
    groups = {}
    by_split = {r:[] for r in SPLITS}
    device = "cuda" if torch.cuda.is_available() else "cpu"
    for c in fit.base.GROUPS:
        groups[c], parts = predict_group(c, bundle, device)
        for role, df in parts.items():
            by_split[role].append(df)
        print("Checked", c, flush=True)
    records = {}
    for role in SPLITS:
        for name, rows in score(role, pd.concat(by_split.pop(role), ignore_index=True)).items():
            records.setdefault(name, []).extend(rows)
        print("Scored", role, flush=True)
    save(bundle/"manifest.json", dict(name="M5-Vrain", leads=LEADS, features=fit.PROTOCOL["input_features"],
                                      groups=groups, frozen=digest(OUT/"frozen.json")))
    records["replay"] = replay(bundle)
    for name, rows in records.items():
        pd.DataFrame(rows).to_csv(REPORT / (name + ".csv"), index=False)
    save(OUT / "evaluated.json", dict(bundle=digest(bundle/"manifest.json"), script=digest(Path(__file__)),
                                      forecast_code=digest(Path(__file__).with_name("predict_m5_vrain.py")),
                                      time=fit.base.clock()))
    print("Verified bundle. No operational forecast overwritten.")


if __name__ == "__main__":
    main()
