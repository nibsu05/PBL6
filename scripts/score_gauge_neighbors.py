"""Evaluation helpers for run_gauge_neighbors.py. All individual predictions stay private."""
import json
from pathlib import Path
import numpy as np
from run_gauge_neighbors import (BASE, OLD, OUT, REPORT, SEEDS, HOUR, PLAN, verify_data,
    verify_freeze, read, save, load, jobs, key, model_path, matrix, prediction, sha)

YEARS={'dev':2024, 'reserved2025':2025, 'external2026':2026}

def get(role,design,h,task,seed=17):
    return np.load(OUT/f'{role}_{key(design,h,task,seed)}.npy',mmap_mode='r')

def predict():
    import lightgbm as lgb
    import pandas as pd
    frozen=verify_freeze()
    assert frozen['lightgbm']==lgb.__version__
    roster=read(OLD/'scaler.json')['roster']
    for role,year in YEARS.items():
        verify_data(role)
        checks={'freeze':sha(OUT/'freeze.json'),'predictions':{},'input':sha(OUT/f'{role}_ready.json')}
        # Verify every key, target and archived benchmark output on the previously scored sets.
        if year<2026:
            cols=['station_id','issue_time_utc']+[f'{s}_h{i}' for i in range(1,7) for s in ('obs','LightGBM_R')]
            original=pd.read_parquet(OLD/f'predictions_{role}.parquet',columns=cols)
            codes=original.station_id.map({s:i for i,s in enumerate(roster)}).to_numpy()
            np.testing.assert_array_equal(codes,load(role,'R')[:,30])
            np.testing.assert_array_equal(pd.DatetimeIndex(original.issue_time_utc).as_unit('ns').asi8,load(role,'time')[:,0])
            for i in range(1,7):
                np.testing.assert_array_equal(original[f'obs_h{i}'].to_numpy(),load(role,'y')[:,i-1])
        design=None
        for job in jobs():
            m,h,task,seed=job
            if design!=m:
                if design is not None: del x
                design=m
                x=matrix(role,m)
            booster=lgb.Booster(model_file=str(model_path(*job)))
            f=prediction(booster,x)
            assert np.isfinite(f).all() and (task!='event' or (f<=1).all())
            if year<2026 and m=='R' and task=='amount' and seed==17:
                np.testing.assert_array_equal(original[f'LightGBM_R_h{h}'].to_numpy(),f)
            path=OUT/f'{role}_{key(*job)}.npy'
            np.save(path,f,allow_pickle=False)
            checks['predictions'][path.name]=sha(path)
        del x
        if year<2026: del original
        save(OUT/f'{role}_verified.json',checks)
        print(role,'verified',len(checks['predictions']),'vectors',len(f),'rows',flush=True)

def blocks(days,width,n_draw=5000):
    # Non-circular moving blocks sampled jointly for all gauges, truncate last block to original length.
    assert days>=width
    rng=np.random.default_rng(231519+width)
    start=rng.integers(0,days-width+1,size=(n_draw,(days+width-1)//width))
    picks=(start[:,:,None]+np.arange(width)).reshape(n_draw,-1)[:,:days]
    ix=picks+np.arange(n_draw)[:,None]*days
    return np.bincount(ix.ravel(),minlength=days*n_draw).reshape(n_draw,days).astype('f8')

def interval(day,pools,ref,new,root=True):
    n=len(day)
    totals=np.column_stack([np.bincount(day,weights=x) for x in (np.ones(n),ref,new)])
    fn=np.sqrt if root else np.asarray
    out={'delta':float(fn(new.mean())-fn(ref.mean()))}
    for width,pool in pools.items():
        count,r,s=(pool@totals).T
        diff=fn(s[count>0]/count[count>0])-fn(r[count>0]/count[count>0])
        out[f'lo{width}'],out[f'hi{width}']=np.quantile(diff,[.025,.975])
    return out

def event_summary(observed,alarm):
    a=int(alarm.sum()); e=int(observed.sum()); hits=int(np.count_nonzero(alarm&observed))
    return dict(events=e,alerts=a,hits=hits,misses=e-hits,false_alarms=a-hits,
                POD=hits/e if e else np.nan,FAR=(a-hits)/a if a else np.nan,
                CSI=hits/(e+a-hits) if e+a>hits else np.nan)

def score():
    import pandas as pd
    from sklearn.metrics import average_precision_score
    frozen=verify_freeze()
    REPORT.mkdir(parents=True,exist_ok=True)
    quantities=[]; events=[]; contrasts=[]; seeds=[]; availability=[]; bymonth=[]
    for role,year in YEARS.items():
        check=read(OUT/f'{role}_verified.json')
        assert check['freeze']==sha(OUT/'freeze.json') and check['input']==sha(OUT/f'{role}_ready.json')
        verify_data(role)
        for f,digest in check['predictions'].items(): assert sha(OUT/f)==digest
        x=load(role,'R')
        dates=(load(role,'time')[:,0]+7*HOUR).astype('datetime64[ns]')
        day=dates.astype('datetime64[D]').astype(int)
        day-=day.min()
        pools={w:blocks(day.max()+1,w) for w in (7,14)}
        station=x[:,30].astype(int); n=len(day)
        dry=x[:,23]<.1
        neighbors=load(role,'S')
        near=neighbors[:,10]>=.1
        observed_count=neighbors[:,8]
        counts=np.bincount(station)
        availability.append(dict(year=year,first=str(dates.min()),last=str(dates.max()),n=n,stations=int((counts>0).sum()),
            missing_all=int((observed_count==0).sum()),median_valid=float(np.median(observed_count)),mean_valid=float(observed_count.mean()),
            dry=int(dry.sum()),dry_near_wet=int((dry&near).sum()),days=int(np.unique(day).size)))
        for h in range(1,7):
            y=load(role,'y')[:,h-1].astype('f8')
            flag=y>=5
            groups={'all':np.ones(n,bool)}
            if h==1:
                groups.update(dry=dry,dry_near_wet=dry&near,dry_near_dry=dry&~near&(observed_count>0),wet=~dry)
            amts={}; briers={}
            for m in (['R','S','L','G'] if h==1 else ['R','S']):
                a=get(role,m,h,'amount').astype('f8')
                p=get(role,m,h,'event').astype('f8')
                amts[m]=(a-y)**2
                briers[m]=(p-flag)**2
                for label,idx in groups.items():
                    head=dict(year=year,h=h,design=m,group=label,n=int(idx.sum()))
                    quantities.append(dict(**head,RMSE=np.sqrt(amts[m][idx].mean()),MAE=np.abs(a[idx]-y[idx]).mean(),
                                          bias=(a[idx]-y[idx]).mean(),Brier=briers[m][idx].mean(),
                                          AP=average_precision_score(flag[idx],p[idx])))
                    for rule,scores,cut in [('fixed_amount',a,5.),('amount',a,None),('event',p,None)]:
                        if cut is None: cut=frozen['models'][key(m,h,rule,17)]['cut']
                        events.append(dict(**head,rule=rule,threshold=cut,**event_summary(flag[idx],scores[idx]>=cut)))
            pairs=[('R','S')]
            if h==1: pairs.extend([('R','L'),('R','G'),('G','S'),('L','S')])
            for ref,m in pairs:
                for name,values in [('RMSE',amts),('Brier',briers)]:
                    gain=values[m]-values[ref]
                    wins=np.bincount(station,weights=gain)<0
                    contrasts.append(dict(year=year,h=h,metric=name,comparison=m+'-'+ref,
                        wins=int(wins.sum()),stations=int((counts>0).sum()),
                        **interval(day,pools,values[ref],values[m],name=='RMSE')))
            if h==1:
                for seed in SEEDS:
                    r,s=[np.sqrt(np.mean((get(role,m,h,'amount',seed).astype('f8')-y)**2)) for m in ('R','S')]
                    seeds.append(dict(year=year,seed=seed,R=r,S=s,delta=s-r))
                for mon in np.unique(x[:,29]):
                    keep=x[:,29]==mon
                    r,s=[np.sqrt(q[keep].mean()) for q in (amts['R'],amts['S'])]
                    bymonth.append(dict(year=year,month=int(mon),n=int(keep.sum()),R=r,S=s,delta=s-r))
        print('Scored',year,n,flush=True)
    for name,rows in [('metrics',quantities),('alerts',events),('paired',contrasts),('seeds',seeds),
                      ('coverage',availability),('monthly_h1',bymonth)]:
        pd.DataFrame(rows).to_csv(REPORT/(name+'.csv'),index=False,float_format='%.10g')
    pd.DataFrame([dict(model=name,**info) for name,info in frozen['models'].items()]).to_csv(REPORT/'fitted.csv',index=False)
    save(REPORT/'protocol.json',dict(**PLAN,model_lock=sha(OUT/'freeze.json'),
        training_code=frozen['source'],scoring_code=sha(Path(__file__))))
    print(pd.DataFrame(contrasts).query('metric=="RMSE" and comparison=="S-R"').round(5).to_string(index=False))
