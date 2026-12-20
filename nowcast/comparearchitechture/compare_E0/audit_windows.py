"""Independent check of masks and all saved labels on three stations."""
from pathlib import Path
import numpy as np
import pandas as pd
here = Path("data/operational/nb15_global_2026_12_18")
assert (here/"compare_E0/results_l1h64/checkpoints").exists(), "Cần chạy 05–07 trước, ở thư mục gốc dự án."
raw = next(Path("data/processed/station_hourly_era5_2026_11_28").glob("*.parquet"))
stations = ["ST009","ST004","ST014"]
d = pd.read_parquet(raw,columns=["station_id","period_end_utc","split","rain_mm"],filters=[("station_id","in",stations),("split","in",["train","cal","dev"])],use_threads=False)
rows = []
for sid in stations:
    for split,tag in [("train","train"),("cal","val"),("dev","test")]:
        f = d[(d.station_id==sid)&(d.split==split)].sort_values("period_end_utc")
        assert f.period_end_utc.diff().dropna().eq(pd.Timedelta(hours=1)).all()
        s = f.rain_mm
        y = np.stack([s.shift(-h) for h in (1,3,6)],axis=1)
        targets = np.isfinite(y).all(axis=1)
        recent = s.rolling(13,min_periods=13).count().eq(13).to_numpy()
        forward = s.iloc[::-1].rolling(13,min_periods=13).count().eq(13).iloc[::-1].to_numpy()
        old = forward & targets & (np.arange(len(s))>=11)
        new = recent & targets
        n = 0
        for root in (here/"compare_E0").glob("results_l*"):
            manifest = pd.read_csv(root/"metrics/split_manifest.csv")
            assert manifest[(manifest.station_id==sid)&(manifest.split==tag)].n_sequences.item() == new.sum()
            if split=="train":
                continue
            for path in root.glob(f"checkpoints/{sid}/E0/*/seed42/{tag}_predictions.parquet"):
                p = pd.read_parquet(path)
                assert (pd.to_datetime(p.t_end_utc,utc=True).reset_index(drop=True)==f.period_end_utc[new].reset_index(drop=True)).all()
                np.testing.assert_array_equal(y[new],p[[f"y_h{h}_mm" for h in (1,3,6)]].to_numpy())
                n+=1
        rows.append(dict(station_id=sid,split=split,original=old.sum(),corrected=new.sum(),
                         removed=int((old&~new).sum()),added=int((new&~old).sum()),prediction_files_verified=n))
result=pd.DataFrame(rows)
print(result.groupby("split").sum(numeric_only=True).to_string())
result.to_csv(here/"window_audit.csv",index=False)
