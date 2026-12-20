"""Only aggregate paired 2024 results. Never deserialize models from the downloaded files."""
from pathlib import Path
import os, io, json, zipfile, gc, sys, hashlib
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = next((p for p in [Path.cwd(),*Path.cwd().parents] if (p/"data/processed").exists()),Path.cwd())
LOCAL = ROOT/"data/operational/nb15_global_2026_12_18"
EVAL = LOCAL/"paired"
EVAL.mkdir(exist_ok=True,parents=True)
ZIP_DIR = Path(os.environ.get("NB14_ZIPS",str(Path.home()/"Downloads")))
ZIPS = list(ZIP_DIR.rglob("*082614*.zip"))
assert len(ZIPS)==3, "NB14_ZIPS phải trỏ vào thư mục chứa ba ZIP kết quả gốc"
SEED = 42
H = [1,3,6]
KEYS = ["station_id","t_end_utc"]
Y = [f"y_h{h}_mm" for h in H]
P = [f"pred_h{h}_mm" for h in H]
def normalize(d):
    d["station_id"] = d.station_id.astype("string")
    d["t_end_utc"] = pd.to_datetime(d.t_end_utc,utc=True).astype("datetime64[ns, UTC]")
    assert d.t_end_utc.dt.tz_convert("Asia/Ho_Chi_Minh").dt.year.eq(2024).all()
    assert not d.duplicated(KEYS).any() and d[KEYS].notna().all().all()
    return d.set_index(KEYS)

def read_nb14():
    pieces = {}
    for f in ZIPS:
        with zipfile.ZipFile(f) as z:
            for cl in range(8):
                name = f"results_regional_cv_full/checkpoints/CL{cl:02d}/E0/tweedie/seed{SEED}/test_predictions.parquet"
                if name in z.namelist():
                    assert cl not in pieces
                    pieces[cl] = pd.read_parquet(io.BytesIO(z.read(name)),columns=KEYS+Y+P,use_threads=False)
    assert len(pieces)==8
    data = normalize(pd.concat(pieces.values(),ignore_index=True))
    assert len(data)==458266
    return data

def read_ref():
    cols = ["station_id","issue_time_utc"]+[f"{m}_h{h}" for m in ("obs","Persistence","LightGBM_R") for h in H]
    ref = pd.read_parquet(ROOT/"data/operational/station_nowcast_2026_11_24/predictions_dev.parquet",columns=cols,use_threads=False)
    return normalize(ref.rename(columns={"issue_time_utc":"t_end_utc",**{f"obs_h{h}":f"y_h{h}_mm" for h in H}}))

def report(label,y,p):
    assert np.isfinite(p).all() and np.isfinite(y).all() and min(p.min(),y.min())>=0
    for j,h in enumerate(H):
        a,b=y[:,j].astype(float),p[:,j].astype(float)
        rec = dict(model=label,lead=h,n=len(a),RMSE=np.mean((b-a)**2)**.5,MAE=np.mean(abs(b-a)),bias=np.mean(b-a))
        for k in (.1,.5,1,5):
            hits = ((a>=k)&(b>=k)).sum()
            rec[f"CSI_{k}"] = hits/((a>=k)|(b>=k)).sum()
            rec[f"POD_{k}"] = hits/(a>=k).sum()
            rec[f"FAR_{k}"] = 1-hits/(b>=k).sum() if (b>=k).any() else np.nan
        yield rec

def intervals(index,y,a,b):
    # Cùng các khối ngày cho mọi trạm, hạn và mô hình.
    day = index.get_level_values("t_end_utc").tz_convert("Asia/Ho_Chi_Minh").dayofyear.to_numpy()-1
    n_days = 366
    day_n = np.bincount(day,minlength=n_days)
    for span in (7,14):
        rng = np.random.default_rng(20261218)
        starts = rng.integers(0,n_days,(5000,(n_days+span-1)//span))
        draw = ((starts[:,:,None]+np.arange(span))%n_days).reshape(5000,-1)[:,:n_days]
        den = day_n[draw].sum(1)
        for j,h in enumerate(H):
            def rms(p):
                daily = np.bincount(day,weights=(p[:,j].astype(float)-y[:,j])**2,minlength=n_days)
                return (daily[draw].sum(1)/den)**.5, (daily.sum()/len(y))**.5
            da,ra = rms(a)
            db,rb = rms(b)
            lo,hi = np.quantile(da-db,[.025,.975])
            yield dict(lead=h,block_days=span,n=len(y),NB14_minus_NB15=ra-rb,lo=lo,hi=hi)

def compare():
    paths = list((LOCAL/"global/nb14/E0/tweedie").glob("*/seed42/test_predictions.parquet"))
    assert len(paths)==1
    root = paths[0].parents[1]
    cfg=json.loads((root/"config.json").read_text(encoding='utf8'))
    assert cfg['power']==1.2 and cfg['lookback']==12 and cfg['leads']==H
    global_df = normalize(pd.read_parquet(paths[0],use_threads=False))
    reg = read_nb14()
    assert set(global_df.index.get_level_values(0))==set(reg.index.get_level_values(0))==set(cfg['ids'])
    idx = reg.index[reg.index.isin(global_df.index)]
    y = reg.loc[idx,Y].to_numpy(float)
    np.testing.assert_array_equal(y,global_df.loc[idx,Y].to_numpy(float))
    a,b = reg.loc[idx,P].to_numpy(float),global_df.loc[idx,P].to_numpy(float)
    counts = dict(nb14=len(reg),nb15=len(global_df),common=len(idx),stations=idx.get_level_values(0).nunique(),
                  only14=len(reg)-len(idx),only15=len(global_df)-len(idx),seed=SEED)
    del reg,global_df
    gc.collect()
    pairs = pd.DataFrame([*report("NB14",y,a),*report("NB15",y,b)])
    pairs.to_csv(EVAL/"NB14_NB15.csv",index=False)
    delta = pd.DataFrame(intervals(idx,y,a,b))
    delta.to_csv(EVAL/"block_intervals.csv",index=False)
    print(pairs[["model","lead","n","RMSE","MAE","CSI_1","POD_5"]].round(5).to_string(index=False))
    print(delta.round(5).to_string(index=False))
    ref = read_ref()
    ok = idx.isin(ref.index)
    lookup = ref.reindex(idx[ok])
    np.testing.assert_array_equal(lookup[Y].to_numpy(float),y[ok])
    all_models = {"NB14":a[ok],"NB15":b[ok]}
    for model in ("LightGBM_R","Persistence"):
        all_models[model] = lookup[[f"{model}_h{h}" for h in H]].to_numpy(float)
    rows = [r for name,p in all_models.items() for r in report(name,y[ok],p)]
    counts["with_baselines"] = int(ok.sum())
    pd.DataFrame(rows).to_csv(EVAL/"four_models.csv",index=False)
    (EVAL/"counts.json").write_text(json.dumps(counts,indent=2),encoding="utf8")
    print(counts)
    if not (LOCAL/"compare_E0/results_comparison/selection.json").exists():
        return
    choices = json.loads((LOCAL/"compare_E0/results_comparison/selection.json").read_text())
    stations = ["ST009","ST004","ST014"]
    three = idx[ok].get_level_values(0).isin(stations)
    idx3, y3 = idx[ok][three],y[ok][three]
    rows = [r for model,p in all_models.items() for r in report(model,y3,p[three])]
    for arch,loss in sorted(set(tuple(v) for v in choices.values())|{("1L/128","tweedie")}):
        tag = "l"+arch.replace("L/","h")
        files = [LOCAL/f"compare_E0/results_{tag}/checkpoints/{sta}/E0/{loss}/seed42/test_predictions.parquet" for sta in stations]
        df = normalize(pd.concat([pd.read_parquet(path).assign(station_id=sta) for sta,path in zip(stations,files)]))
        df = df.reindex(idx3)
        np.testing.assert_array_equal(df[Y].to_numpy(float),y3)
        rows.extend(report(arch+" "+loss,y3,df[P].to_numpy(float)))
    pd.DataFrame(rows).to_csv(EVAL/"three_stations.csv",index=False)
    print("3 stations",len(idx3))
if __name__=="__main__":
    compare()
