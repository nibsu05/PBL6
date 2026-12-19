"""Exploratory addition after the first analysis. Do not modify the main test or the deployed model."""
from pathlib import Path
import gc
import lightgbm as lgb
import numpy as np
import pandas as pd
from run_gauge_neighbors import (OUT, REPORT, SEEDS, verify_freeze, verify_data, sha, load, read, save,
                                 prediction, cutoff, model_path, key)
from score_gauge_neighbors import get, YEARS, blocks, interval, event_summary, HOUR

EXT=OUT/'scales'
PLAN=dict(status='Exploratory: decided after seeing S and G. No external confirmation.',
          designs='G = R plus other-gauge aggregates. SG = R + 16 nearby + 5 other-gauge features.',
          compare='h1 and h2 pooled RMSE, Brier and alarms at 2023 budget. Five paired seeds for h1 amount.',
          controls='Same samples, covariates and optimization as before. Reuse G h1 and all R/S. No retuning.')

def features(role,m):
    return np.column_stack([load(role,k) for k in (['R','S','G'] if m=='SG' else ['R','G'])])

def jobs():
    for m in ('G','SG'):
        for h in (1,2):
            for seed in (SEEDS if h==1 else [17]):
                yield m,h,'amount',seed
            yield m,h,'event',17

def path_for(job):
    if job[0]=='G' and job[1]==1 and job[3]==17: return model_path(*job)
    return EXT/(key(*job)+'.txt')

def fit():
    frozen=verify_freeze()
    EXT.mkdir(exist_ok=True)
    if (EXT/'plan.json').exists(): assert read(EXT/'plan.json')==PLAN
    else: save(EXT/'plan.json',PLAN)
    if (EXT/'freeze.json').exists():
        lock=read(EXT/'freeze.json')
        assert lock['base']==sha(OUT/'freeze.json')
        for job in jobs(): assert sha(path_for(job))==lock['models'][key(*job)]['sha256']
        return lock
    for role in ('train','cal'): verify_data(role)
    records={}
    for design in ('G','SG'):
        a=features('train',design)
        b=features('cal',design)
        for job in jobs():
            m,h,task,seed=job
            if m!=design: continue
            name=key(*job)
            if name in frozen['models']:
                records[name]=frozen['models'][name]
                continue
            binary=task=='event'
            params=dict(objective='binary' if binary else 'regression',metric='binary_logloss' if binary else 'rmse',
                        learning_rate=.07,num_leaves=31,min_data_in_leaf=128,max_bin=63,seed=seed,
                        num_threads=4,verbosity=-1,deterministic=True,force_col_wise=True)
            def label(role):
                v=load(role,'y')[:,h-1].copy()
                return v>=5 if binary else v
            tree=lgb.train(params,lgb.Dataset(a,label=label('train'),categorical_feature=[30]),
                num_boost_round=250,valid_sets=[lgb.Dataset(b,label=label('cal'),categorical_feature=[30])],
                callbacks=[lgb.early_stopping(20,verbose=False)])
            path=path_for(job)
            tree.save_model(str(path),num_iteration=tree.best_iteration)
            p=prediction(tree,b)
            t=cutoff(p,14346)
            records[name]=dict(sha256=sha(path),trees=tree.best_iteration,cut=t,
                calibration_alerts=int((p.astype('f8')>=t).sum()),cal_mse=float(np.mean((p-label('cal'))**2,dtype='f8')))
            print('Fit',name,tree.best_iteration,records[name]['calibration_alerts'],flush=True)
            del tree
            gc.collect()
        del a,b
    lock={'models':records,'base':sha(OUT/'freeze.json'),'source':sha(Path(__file__))}
    save(EXT/'freeze.json',lock)
    return lock

def main():
    lock=fit()
    results=[]; intervals=[]; sensitivities=[]
    orig=verify_freeze()['models']
    for role,year in YEARS.items():
        verify_data(role)
        values={}
        for m in ('G','SG'):
            x=features(role,m)
            for job in jobs():
                if job[0]!=m: continue
                if key(*job) in orig: p=get(role,*job)
                else: p=prediction(lgb.Booster(model_file=str(path_for(job))),x)
                values[job]=p
            del x
        dates=(load(role,'time')[:,0]+7*HOUR).astype('datetime64[ns]')
        day=dates.astype('datetime64[D]').astype(int)
        day-=day.min()
        pools={w:blocks(day.max()+1,w) for w in (7,14)}
        sid=load(role,'R')[:,30].astype(int)
        dry=load(role,'R')[:,23]<.1
        for h in (1,2):
            y=load(role,'y')[:,h-1].astype('f8')
            flag=y>=5
            mse={}; brier={}
            for m in ('R','S','G','SG'):
                def pred(task,seed=17):
                    args=(m,h,task,seed)
                    return (values[args] if m in ('G','SG') else get(role,*args)).astype('f8')
                a=pred('amount')
                p=pred('event')
                mse[m]=(a-y)**2; brier[m]=(p-flag)**2
                cut=(orig|lock['models'])[key(m,h,'event',17)]['cut']
                for label,ix in [('all',np.ones(len(p),bool)),('dry',dry)]:
                    results.append(dict(year=year,h=h,model=m,group=label,n=int(ix.sum()),
                        RMSE=np.sqrt(mse[m][ix].mean()),MAE=np.abs(a[ix]-y[ix]).mean(),Brier=brier[m][ix].mean(),
                        threshold=cut,**event_summary(flag[ix],p[ix]>=cut)))
                if h==1:
                    for seed in SEEDS:
                        rmse=np.sqrt(((pred('amount',seed)-y)**2).mean())
                        sensitivities.append(dict(year=year,model=m,seed=seed,rmse=rmse))
            for ref,m in [('R','SG'),('R','G'),('G','SG'),('S','SG')]:
                for metric,v in [('RMSE',mse),('Brier',brier)]:
                    intervals.append(dict(year=year,h=h,comparison=m+'-'+ref,metric=metric,
                               wins=int((np.bincount(sid,weights=v[m]-v[ref])<0).sum()),
                               **interval(day,pools,v[ref],v[m],metric=='RMSE')))
    for name,rows in [('metrics',results),('intervals',intervals),('seeds',sensitivities)]:
        pd.DataFrame(rows).to_csv(REPORT/f'scales_{name}.csv',index=False)
    save(REPORT/'scales_protocol.json',dict(**PLAN,lock=sha(EXT/'freeze.json'),models=lock['models']))
    print(pd.DataFrame(results).query('group=="all" and h==1').round(5).to_string(index=False))

if __name__=='__main__':
    main()
