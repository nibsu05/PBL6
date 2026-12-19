"""Build train-only regionalization and one common, source-consistent cohort for M2-M6."""
import hashlib, json
from itertools import combinations
from pathlib import Path
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'data/operational/regional_5seed_2026_12_18'
RAW=ROOT/'data/processed/station_hourly_era5_2026_11_28/PBL6_TRAM_GIO_ERA5_CAP_NHAT_2026_11_28.parquet'
FEATURES='t2m_c rain_mm wind_speed rh2m_pct sp_hpa delta_t2m delta_rain delta_wind_speed delta_rh delta_pressure month u850 v850'.split()
SEEDS=[7,17,29,42,2024]
SPLITS=['train','cal','dev','reserved2025']
H=[1,3,6]

def digest(path):
    with path.open('rb') as fp:
        return hashlib.file_digest(fp,'sha256').hexdigest()

def save(path,data):
    tmp=path.with_suffix('.part')
    tmp.write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding='utf8')
    tmp.replace(path)

def grouping(pf):
    fields=['t2m_c','rh2m_pct','sp_hpa','cape','tcwv','q850_gkg']
    stats={}
    geo={}
    mapping={}
    for i in range(pf.num_row_groups):
        f=pf.read_row_group(i,columns=['station_id','latitude','longitude','rain_mm','split','period_end_utc']+fields,use_threads=False).to_pandas()
        sid=f.station_id.iloc[0]
        assert f.station_id.nunique()==1 and sid not in mapping
        mapping[sid]=i
        geo[sid]=[float(f.latitude.iloc[0]),float(f.longitude.iloc[0])]
        m=f[f.split=='train']
        if m.rain_mm.notna().mean()<.90 or m.rain_mm.sum()<=0:continue
        # Keep NB14's UTC calendar convention for grouping; no calibration/dev rows.
        m=m[m.period_end_utc.dt.year.between(2021,2022)]
        a=m.groupby(m.period_end_utc.dt.month)[fields].mean().astype('float64')
        assert a.shape==(12,6) and a.notna().all().all()
        stats[sid]=(a.std(ddof=0)/a.mean()*100).to_numpy()
    return group(stats,geo,5.),mapping

def dist(p,q):
    a,b=np.radians(p)
    c,d=np.radians(q)
    return 12742*np.arcsin(np.sqrt(np.sin((a-c)/2)**2+np.cos(a)*np.cos(c)*np.sin((b-d)/2)**2))
def group(stats,geo,threshold):
    ids=sorted(stats)
    cv=np.array([stats[x] for x in ids])
    xy=np.array([geo[x] for x in ids])
    def valid(mem):
        v=cv[mem]
        return np.mean(v.std(axis=0)/v.mean(axis=0)*100)<=threshold
    members={i:[i] for i in range(len(ids))}
    while True:
        best=None
        cen={i:xy[m].mean(0) for i,m in members.items()}
        for i,j in combinations(members,2):
            m=members[i]+members[j]
            if len(m)>10:continue
            d=dist(cen[i],cen[j])
            if d>30 or (best and d>=best[0]):continue
            if valid(m):best=d,i,j
        if best is None:break
        _,i,j=best
        members[i].extend(members.pop(j))
    for i in list(members):
        if i not in members or len(members[i])!=1:continue
        opts=[(dist(xy[m].mean(0),xy[members[i][0]]),j) for j,m in members.items() if j!=i and len(m)<10 and valid(m+members[i])]
        if opts:members[min(opts)[1]].extend(members.pop(i))
    groups=sorted(members.values(),key=lambda m:xy[m,1].mean())
    return [sorted(ids[i] for i in m) for m in groups]

def pack(pf,ids,mapping,name):
    cols=['station_id','split','period_end_utc','gauge_source_code','rain_mm','u10','v10','t2m_c','rh2m_pct','sp_hpa','u850','v850','y_h1_mm','y_h3_mm','y_h6_mm']
    xx=[]; yy=[]; valid=None
    for sid in ids:
        f=pf.read_row_group(mapping[sid],columns=cols,use_threads=False).to_pandas()
        f=f[f.period_end_utc<pd.Timestamp('2026-01-01',tz='UTC')].reset_index(drop=True)
        assert f.period_end_utc.diff().dropna().eq(pd.Timedelta(hours=1)).all()
        if not xx:
            dt=f.period_end_utc
            split=f.split
        assert f.period_end_utc.equals(dt) and f.split.equals(split)
        f['wind_speed']=np.hypot(f.u10.astype(float),f.v10.astype(float))
        for c,k in zip(FEATURES[:5],FEATURES[5:10]):
            f[k]=f[c].diff()
        f['month']=dt.dt.tz_convert('Asia/Ho_Chi_Minh').dt.month
        values=f[FEATURES].to_numpy('float32')
        rain=f.rain_mm.to_numpy()
        target=f[[f'y_h{h}_mm' for h in H]].to_numpy('float32')
        for j,h in enumerate(H):
            real=rain[h:]
            mask=np.isfinite(target[:-h,j])
            assert np.array_equal(target[:-h,j][mask],real[mask])
        # All train/cal/dev/2025 observations are legacy; disallow any cross-source windows.
        present=np.isfinite(rain)&(f.gauge_source_code.to_numpy()==0)
        history=np.isfinite(values).all(1)
        eligible=np.zeros(len(f),bool)
        eligible[12:-6]=(np.lib.stride_tricks.sliding_window_view(present,19).all(1)
                        &np.lib.stride_tricks.sliding_window_view(history,12).all(1)[1:-6]
                        &np.isfinite(target[12:-6]).all(1))
        valid=eligible if valid is None else valid&eligible
        xx.append(values); yy.append(target)
    x=np.stack(xx,axis=1)
    y=np.stack(yy,axis=1)
    indices={}
    for s,last in zip(SPLITS,[2022,2023,2024,2025]):
        mask=split.eq(s).to_numpy()
        idx=np.flatnonzero(valid&mask&np.roll(mask,12))
        assert len(idx) and (dt.iloc[idx[-1]]+pd.Timedelta(hours=6)<=pd.Timestamp(f'{last+1}-01-01',tz='Asia/Ho_Chi_Minh'))
        indices[s]=idx[::2] if s=='train' else idx
    # Weight each historical row by its actual multiplicity in training windows.
    counts=np.bincount((indices['train'][:,None]-np.arange(12)).ravel(),minlength=len(x))
    a=x[counts>0].astype('float64')
    w=counts[counts>0,None,None]
    n=w.sum()*len(ids)
    mean=(a*w).sum((0,1))/n
    std=np.sqrt((((a-mean)**2)*w).sum((0,1))/n)
    std[std<1e-6]=1
    mean=mean.astype('float32');std=std.astype('float32')
    path=OUT/(name+'.npz')
    np.savez(path,x=(x-mean)/std,y=y,mean=mean,std=std,ids=np.array(ids),
             time=dt.array.as_unit('ns').asi8,**indices)
    return dict(stations=ids,counts={s:len(v) for s,v in indices.items()},sha256=digest(path))

def main():
    OUT.mkdir(exist_ok=True,parents=True)
    if (OUT/'protocol.json').exists():raise FileExistsError('Use a new version for a changed protocol')
    pf=pq.ParquetFile(RAW)
    groups,mapping=grouping(pf)
    assert len(groups)==8 and sum(map(len,groups))==56
    parts={}
    for i,g in enumerate(groups):
        c=f'CL{i:02}'
        parts[c]=pack(pf,g,mapping,c)
        print(c,len(g),parts[c]['counts'],flush=True)
    save(OUT/'protocol.json',dict(seeds=SEEDS,features=FEATURES,history=12,leads=H,train_stride=2,
        raw_sha256=digest(RAW),preparation_sha256=digest(Path(__file__)),clusters=parts,
        primary='M5 minus M4, pooled 3-hour RMSE, 2025 matched samples, paired 7/14-day bootstrap',
        secondary='M4-M3, M3-M2, M6-M5. Thresholds 1 and 5 mm. Exploratory, 2025 seen in previous studies.'))
if __name__=='__main__':main()
