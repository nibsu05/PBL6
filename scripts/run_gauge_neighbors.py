"""Paired rain-only spatial nowcast. Private files stay outside Git. Run prepare, fit, score in order."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter

import numpy as np

BASE = Path(__file__).resolve().parents[1]
DATA = BASE/'data'
OUT = DATA/'operational/gauge_neighbors_2026_12_19'
OLD = DATA/'operational/station_nowcast_2026_11_24'
EVENT = DATA/'operational/station_nowcast_alerts_2026_11_24'
REPORT = BASE/'reports/gauge_neighbors_2026_12_19'
HOUR = 3600 * 10**9
SEEDS = [17, 7, 29, 42, 2024]
ROLES = {'train': 1032811, 'cal': 676870, 'dev': 680282, 'reserved2025': 679461, 'external2026': None}
LOCAL = [f'k{k}_{name}' for k in (3, 8) for name in
         ('count','mean','max','wet_fraction','idw','mean_lag1','mean3','max3')]
CORE = [f'rain_lag{i}' for i in reversed(range(24))]+['sum3','sum6','sum24','max6','max24','month','station']
DESIGNS = {'R': [], 'S': LOCAL, 'L': ['delay_'+n for n in LOCAL],
           'G': ['regional_count','regional_mean','regional_max','regional_wet_fraction','regional_mean_lag1']}
PLAN = dict(
    study='Retrospective follow-up. Previously reviewed 2025. 2026 is partial modern-channel replication, not live.',
    selection='Train 2021-22, early stopping and alarm count on 2023 only. All scores for 2024, 2025 and modern 2026.',
    primary='2025 pooled RMSE in mm, S minus R at h1, seed 17. Require both paired 7/14-day 95% intervals below zero.',
    secondary='h2-h6, station wins, MAE, h1 Brier, average precision, alarms with 2023 count, dry previous hour, G and L. Exploratory.',
    neighbors='Nearest 3 and 8 other train gauges within 40 km. Ignore missing, report count. Use same source. G excludes self. L refit with neighbor observations through t-1.',
    alert='Predict event >=5 mm in one hour. Freeze cutoffs on 2023 using 14346 alerts per horizon (persistence).',
    timing='Observation end <= issue time, not a guarantee of data receipt. No future weather, no ERA5 inputs.',
    seeds=SEEDS, sensitivity='Paired re-fits for h1 amount only. LightGBM seed controls bin sampling, no row/feature bagging.',
    controls='G and L for amount at h1 and event h1. S and R both outputs at six leads. Reuse frozen R seed 17.',
    bootstrap='5000 paired moving-block draws across local calendar days, all stations kept together, 7 and 14 days.',
    roles=ROLES, features=DESIGNS, core=CORE,
    sha17='51d215768370ecffc45f9bf275c3377745b643029926eaa2ec942f2d36488476',
    sha28='229138e7538ad05b336ee8496a7f48c52e459c41fa988f0c72245ab31dcad473')

def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def read(p):
    return json.loads(p.read_text(encoding='utf-8'))

def save(p, obj):
    tmp=p.with_suffix(p.suffix+'.tmp')
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False)+'\n',encoding='utf-8')
    tmp.replace(p)

def distances(coords):
    lat,lon=np.deg2rad(np.asarray(coords)).T
    a=np.sin((lat[:,None]-lat)/2)**2+np.cos(lat[:,None])*np.cos(lat)*np.sin((lon[:,None]-lon)/2)**2
    d=12742*np.arcsin(np.sqrt(np.clip(a,0,1)))
    np.fill_diagonal(d,np.inf)
    return d

def safe_ratio(num,den):
    return np.divide(num,den,out=np.full_like(num,np.nan,dtype='f4'),where=den>0)

def summary(x):
    ok=np.isfinite(x)
    n=ok.sum(1)
    mx=np.max(x,axis=1,initial=-np.inf,where=ok)
    mx[n==0]=np.nan
    return [n,safe_ratio(np.nansum(x,axis=1),n),mx,safe_ratio((x>=0.1).sum(1),n)]

def local_features(rain, times, neighbors, dist):
    # rain[time, station]. Only the target's availability defines the sample.
    result=[]
    for k in (3,8):
        ids=neighbors[:k]
        a,b,c=[rain[(times-i)[:,None],ids] for i in (0,1,2)]
        weights=1/(dist[ids]+1.0)
        wmean=safe_ratio(np.nansum(a*weights,axis=1),np.isfinite(a)@weights)
        total=np.where(np.isfinite(a)&np.isfinite(b)&np.isfinite(c),a+b+c,np.nan)
        result.extend(summary(a)+[wmean,summary(b)[1]]+summary(total)[1:3])
    return np.column_stack(result).astype('f4')

def regional_features(rain,times,station):
    others=np.delete(np.arange(rain.shape[1]),station)
    return np.column_stack(summary(rain[times[:,None],others])+[summary(rain[(times-1)[:,None],others])[1]])

def core_features(rain,times,month,station_number):
    rows=rain[times[:,None]+np.arange(-23,1)]
    return np.column_stack([rows,*[rows[:,-k:].sum(1) for k in (3,6,24)],
                            *[rows[:,-k:].max(1) for k in (6,24)],month[times],
                            np.full(len(times),station_number,dtype='f4')]).astype('f4')

def prepare(day,roles):
    import pandas as pd
    import pyarrow.parquet as pq
    p,=(DATA/'processed'/f'station_hourly_era5_2026_11_{day}').glob('*.parquet')
    assert sha(p)==PLAN['sha'+day], 'Source release mismatch'
    roster=read(OLD/'scaler.json')
    stations=roster['train_stations']
    assert len(stations)==len(set(stations))==79
    channel=int(day=='28')
    pf=pq.ParquetFile(p)
    ids={pf.read_row_group(i,columns=['station_id']).column(0)[0].as_py():i for i in range(pf.num_row_groups)}
    assert len(ids)==pf.num_row_groups
    xy=[]; indexes={r:[] for r in roles}
    for j,s in enumerate(stations):
        frame=pf.read_row_group(ids[s],columns=['period_end_utc','station_id','latitude','longitude','rain_mm',
                               'gauge_source_code','split','sample_ready_r1']).to_pandas()
        assert frame.station_id.eq(s).all()
        dt=pd.DatetimeIndex(frame.period_end_utc).as_unit('ns').tz_convert('Asia/Ho_Chi_Minh')
        if j==0:
            axis=dt
            assert (np.diff(dt.asi8)==HOUR).all()
            rain=np.full((len(dt),len(stations)),np.nan,dtype='f4')
            month=dt.month.to_numpy('f4')
        assert dt.equals(axis)
        assert frame.latitude.nunique()==frame.longitude.nunique()==1
        xy.append([frame.latitude.iloc[0],frame.longitude.iloc[0]])
        val=frame.rain_mm.to_numpy('f4')
        ok=(frame.gauge_source_code.to_numpy()==channel)&np.isfinite(val)&(val>=0)
        rain[ok,j]=val[ok]
        complete=np.zeros(len(dt),bool)
        complete[23:-6]=np.lib.stride_tricks.sliding_window_view(ok,30).all(1)
        for r in roles:
            if channel:
                mask=complete & (dt.year==2026)
            else:
                mask=frame.split.eq(r).to_numpy() & frame.sample_ready_r1.to_numpy(bool)
                assert complete[mask].all()
            indexes[r].append(np.flatnonzero(mask))
    d=distances(xy)
    nearby=[np.argsort(row,kind='stable')[:8] for row in d]
    nearby=[idx[d[j,idx]<=40] for j,idx in enumerate(nearby)]
    geometry={'stations':stations,'neighbors':[[int(i) for i in idx] for idx in nearby]}
    path=OUT/'geometry_private.json'
    if path.exists(): assert geometry==read(path)
    else: save(path,geometry)
    for role,parts in indexes.items():
        n=sum(map(len,parts))
        assert n>0 and ROLES[role] in (None,n), (role,n)
        def arr(name,shape,dtype='f4'):
            return np.lib.format.open_memmap(OUT/f'{role}_{name}.npy',mode='w+',shape=(n,shape),dtype=dtype)
        core=arr('R',len(CORE)); y=arr('y',6); time=arr('time',1,'i8')
        spatial={m:arr(m,len(DESIGNS[m])) for m in ('S','L','G')}
        a=0
        for j,(s,t) in enumerate(zip(stations,parts)):
            if not len(t): continue
            rows=slice(a,a+len(t)); a+=len(t)
            core[rows]=core_features(rain[:,j],t,month,roster['roster'].index(s))
            time[rows,0]=dt.asi8[t]
            y[rows]=rain[t[:,None]+np.arange(1,7),j]
            spatial['S'][rows]=local_features(rain,t,nearby[j],d[j])
            spatial['L'][rows]=local_features(rain,t-1,nearby[j],d[j])
            spatial['G'][rows]=regional_features(rain,t,j)
        assert a==n and np.isfinite(y).all() and np.isfinite(core).all()
        for obj in (core,time,y,*spatial.values()): obj.flush()
        print(role,n,'rows, missing all 8:',int((spatial['S'][:,8]==0).sum()),flush=True)
        del core,time,y,spatial,obj
        save(OUT/f'{role}_ready.json',{'n':n,'hashes':{p.name:sha(p) for p in OUT.glob(role+'_*.npy')}})

def load(role,part):
    return np.load(OUT/f'{role}_{part}.npy',mmap_mode='r')

def matrix(role,design):
    x=load(role,'R')
    if design=='R': return x
    return np.column_stack((x,load(role,design)))

def jobs():
    for m in ('R','S','L','G'):
        for h in (range(1,7) if m in ('R','S') else [1]):
            for task in ('amount','event'):
                yield m,h,task,17
        if m in ('R','S'):
            for seed in SEEDS[1:]: yield m,1,'amount',seed

def key(m,h,task,seed):
    return f'{m}_{task}_h{h}_seed{seed}'

def model_path(m,h,task,seed):
    if m=='R' and seed==17:
        return OLD/f'LightGBM_R_h{h}.txt' if task=='amount' else EVENT/f'LightGBM_event_h{h}.txt'
    return OUT/(key(m,h,task,seed)+'.txt')

def cutoff(x,budget):
    x=x.astype('f8')
    assert 0<budget<len(x) and np.isfinite(x).all()
    t=np.partition(x,-budget)[-budget]
    return float(t if (x>=t).sum()<=budget else np.nextafter(t,np.inf))

def prediction(model,x):
    return model.predict(x,num_threads=4).clip(0).astype('f4')

def verify_data(role):
    for name,digest in read(OUT/f'{role}_ready.json')['hashes'].items():
        assert sha(OUT/name)==digest,name

def fit():
    import lightgbm as lgb
    import gc
    if (OUT/'freeze.json').exists():
        verify_freeze()
        return
    for role in ['train','cal']: verify_data(role)
    old=read(OLD/'fit_manifest.json')
    policy=read(EVENT/'fit_manifest.json')
    assert sha(OLD/'fit_manifest.json')==policy['amount_manifest_sha256']
    assert old['lightgbm_version']==lgb.__version__
    budget=int((load('cal','R')[:,23]>=5).sum())
    assert budget==policy['cal_budget']==14346
    all_models={}
    for m in DESIGNS:
        x=matrix('train',m)
        v=matrix('cal',m)
        for job in jobs():
            if job[0]!=m: continue
            _,h,task,seed=job
            name=key(*job)
            path=model_path(*job)
            started=perf_counter()
            y=load('train','y')[:,h-1]
            b=load('cal','y')[:,h-1]
            binary=task=='event'
            if binary: y,b=y>=5,b>=5
            if m=='R' and seed==17:
                expected=(policy['models'] if binary else old['artifacts'])[path.name]
                assert sha(path)==expected
            elif not path.exists() or not (OUT/(name+'.json')).exists():
                settings=dict(objective='binary' if binary else 'regression',
                              metric='binary_logloss' if binary else 'rmse',learning_rate=.07,
                              num_leaves=31,min_data_in_leaf=128,max_bin=63,seed=seed,num_threads=4,
                              verbosity=-1,deterministic=True,force_col_wise=True)
                train=lgb.Dataset(x,label=y,categorical_feature=[30])
                valid=lgb.Dataset(v,label=b,categorical_feature=[30])
                booster=lgb.train(settings,train,num_boost_round=250,valid_sets=[valid],
                    callbacks=[lgb.early_stopping(20,verbose=False)])
                booster.save_model(str(path),num_iteration=booster.best_iteration)
                del booster,train,valid
                gc.collect()
            else:
                assert sha(path)==read(OUT/(name+'.json'))['sha256']
            model=lgb.Booster(model_file=str(path))
            pred=prediction(model,v)
            t=cutoff(pred,budget)
            if m=='R' and seed==17:
                orig=policy['probability_cutoffs' if binary else 'amount_cutoffs'][h-1]
                assert np.isclose(orig,t,rtol=1e-6), (t,orig)
                t=orig
            rec=dict(sha256=sha(path),trees=model.num_trees(),cut=t,
                     calibration_alerts=int((pred.astype('f8')>=t).sum()),cal_mse=float(np.mean((b-pred)**2,dtype='f8')))
            save(OUT/(name+'.json'),rec)
            all_models[name]=rec
            print(name,rec['trees'],rec['calibration_alerts'],round(perf_counter()-started,1),'s',flush=True)
            del pred,model
        del x,v
        gc.collect()
    save(OUT/'freeze.json',dict(plan=sha(OUT/'plan.json'),geometry=sha(OUT/'geometry_private.json'),
         source=sha(Path(__file__)),train=sha(OUT/'train_ready.json'),cal=sha(OUT/'cal_ready.json'),
         models=all_models,lightgbm=lgb.__version__))
    print('Frozen',len(all_models),'models',flush=True)

def verify_freeze():
    frozen=read(OUT/'freeze.json')
    for job in jobs():
        assert frozen['models'][key(*job)]['sha256']==sha(model_path(*job))
    assert frozen['plan']==sha(OUT/'plan.json') and frozen['geometry']==sha(OUT/'geometry_private.json')
    for role in ('train','cal'): assert frozen[role]==sha(OUT/f'{role}_ready.json')
    return frozen

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage',choices=['prepare','fit','predict','score'])
    args=parser.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    plan=OUT/'plan.json'
    if plan.exists(): assert read(plan)==PLAN
    else: save(plan,PLAN)
    if args.stage=='prepare':
        assert not (OUT/'freeze.json').exists()
        prepare('17',['train','cal'])
    elif args.stage=='fit':
        fit()
    elif args.stage=='predict':
        from score_gauge_neighbors import predict
        verify_freeze()
        prepare('17',['dev','reserved2025'])
        prepare('28',['external2026'])
        predict()
    else:
        from score_gauge_neighbors import score
        score()

if __name__=='__main__':
    main()
