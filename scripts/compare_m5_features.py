"""Paired CSI contrasts on the original frozen five-seed regional predictions."""
import math
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/operational/regional_5seed_2026_12_18/scores"
DEST = ROOT / "reports/m5_vrain_2026_12_19"
SEEDS = [7,17,29,42,2024]
PAIRS = [("M4","M3"), ("M5","M4"), ("M5","M3"), ("M5","M2"), ("M6","M5")]


def pools(n, days):
    # Match the paired moving-day bootstrap in evaluate_regional_5seed.blocks.
    rng = np.random.default_rng(20261218 + days)
    starts = rng.integers(n, size=(5000, math.ceil(n/days)))
    return np.array([np.bincount((row[:,None]+np.arange(days)).ravel()[:n] % n, minlength=n)
                     for row in starts], dtype="float64")


def compare(split, year):
    source = BASE / split
    files = source / "predictions_private.parquet"
    raw = pd.read_parquet(files, columns=["paired","issue_time_utc"])
    df = raw.loc[raw.paired]
    stamps = df.issue_time_utc.dt.tz_convert("Asia/Ho_Chi_Minh").dt.normalize()
    day = (stamps - stamps.min()).dt.days.to_numpy()
    pool = {k:pools(int(day.max())+1,k) for k in (7,14)}
    scores = pd.read_csv(source / "scores.csv")
    scores = scores[(scores.scope == "paired") & (scores.run == "ensemble")].set_index(["model","h"])
    results = []
    for h in [1,3,6]:
        y = pd.read_parquet(files, columns=[f"obs_h{h}"]).loc[df.index].to_numpy().ravel()
        estimates, sims = {}, {}
        for m in ["M2","M3","M4","M5","M6"]:
            cols = [f"{m}_{s}_h{h}" for s in SEEDS]
            values = pd.read_parquet(files,columns=cols).loc[df.index].to_numpy("f8")
            if not np.isfinite(values).all():
                raise ValueError("Incomplete paired predictions")
            for threshold in [1,5]:
                wet = y >= threshold
                alarm = values.mean(1) >= threshold
                daily = np.column_stack([np.bincount(day,weights=x) for x in (wet&alarm,wet|alarm)])
                hits,union = daily.sum(0)
                np.testing.assert_allclose(hits/union, scores.loc[(m,h), f"csi{threshold}"],atol=1e-9)
                flagged = values >= threshold
                per_seed = (flagged & wet[:,None]).sum(0)/(flagged | wet[:,None]).sum(0)
                estimates[m,threshold] = (hits/union, per_seed)
                for k, weights in pool.items():
                    totals = weights @ daily
                    sims[m,threshold,k] = totals[:,0]/totals[:,1]
        for a,b in PAIRS:
            for threshold in [1,5]:
                first,sa = estimates[a,threshold]
                second,sb = estimates[b,threshold]
                row = dict(year=year,n=len(y),h=h,threshold=threshold,contrast=a+"-"+b,
                           first=first,second=second,delta=first-second,seeds_higher=int((sa>sb).sum()))
                for k in pool:
                    diff = sims[a,threshold,k]-sims[b,threshold,k]
                    row[f"low{k}"],row[f"high{k}"] = np.quantile(diff,[.025,.975])
                results.append(row)
    return results


if __name__ == "__main__":
    DEST.mkdir(exist_ok=True, parents=True)
    rows = pd.DataFrame(compare("dev",2024)+compare("reserved2025",2025))
    rows.to_csv(DEST / "regional_csi_contrasts.csv",index=False)
    print(rows[(rows.threshold==5)&(rows.contrast=="M5-M4")].round(5).to_string(index=False))
