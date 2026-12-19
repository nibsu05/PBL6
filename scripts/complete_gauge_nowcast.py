"""Complete SG leads 3-6 and score a common 56-station subset without tuning. Offline only."""
import gc
from pathlib import Path
import numpy as np
import pandas as pd
import lightgbm as lgb
from run_gauge_neighbors import (OUT,OLD,REPORT,SEEDS,HOUR,verify_freeze,verify_data,read,save,sha,
                                 load,cutoff,prediction,key)
from score_gauge_neighbors import YEARS,get,blocks,interval,event_summary
from compare_gauge_scales import features,EXT,path_for

PACK=OUT/'complete'

def sgpath(h,task,seed=17):
    job=('SG',h,task,seed)
    return path_for(job) if h<=2 else PACK/(key(*job)+'.txt')

def complete():
    verify_freeze()
    earlier=read(EXT/'freeze.json')
    assert earlier['base']==sha(OUT/'freeze.json')
    PACK.mkdir(exist_ok=True)
    plan=dict(stage='Exploratory after h1/h2. No change to settings. Complete SG to all six hourly leads.',
              cross_check='2025, 440035 paired keys, the same LightGBM R as in the neural study. Compare pipelines, not pure architecture.',
              parents=[sha(OUT/'freeze.json'),sha(EXT/'freeze.json')])
    if (PACK/'plan.json').exists(): assert read(PACK/'plan.json')==plan
    else: save(PACK/'plan.json',plan)
    if (PACK/'freeze.json').exists():
        record=read(PACK/'freeze.json')
        assert record['plan']==sha(PACK/'plan.json')
        for name,r in record['models'].items():
            assert sha((EXT if name in earlier['models'] else PACK)/(name+'.txt'))==r['sha256']
        return record
    rows={k:v for k,v in earlier['models'].items() if k.startswith('SG_')}
    for k,v in rows.items(): assert sha(EXT/(k+'.txt'))==v['sha256']
    for role in ('train','cal'): verify_data(role)
    x=features('train','SG')
    v=features('cal','SG')
    for h in (3,4,5,6):
        for task in ('amount','event'):
            binary=task=='event'
            params=dict(objective='binary' if binary else 'regression',metric='binary_logloss' if binary else 'rmse',
                        learning_rate=.07,num_leaves=31,min_data_in_leaf=128,max_bin=63,seed=17,
                        num_threads=4,verbosity=-1,deterministic=True,force_col_wise=True)
            def label(role):
                a=load(role,'y')[:,h-1].copy()
                return a>=5 if binary else a
            model=lgb.train(params,lgb.Dataset(x,label=label('train'),categorical_feature=[30]),
                num_boost_round=250,valid_sets=[lgb.Dataset(v,label=label('cal'),categorical_feature=[30])],
                callbacks=[lgb.early_stopping(20,verbose=False)])
            path=sgpath(h,task)
            model.save_model(str(path),num_iteration=model.best_iteration)
            pred=prediction(model,v)
            t=cutoff(pred,14346)
            name=key('SG',h,task,17)
            rows[name]=dict(sha256=sha(path),trees=model.best_iteration,cut=t,calibration_alerts=int((pred.astype('f8')>=t).sum()))
            print(name,rows[name]['trees'],rows[name]['calibration_alerts'],flush=True)
            del model
            gc.collect()
    result=dict(models=rows,source=sha(Path(__file__)),plan=sha(PACK/'plan.json'))
    save(PACK/'freeze.json',result)
    return result

def cross_check():
    role='reserved2025'
    p=OUT.parent/'regional_5seed_2026_12_18/scores'/role/'predictions_private.parquet'
    roster=read(OLD/'scaler.json')['roster']
    sid=load(role,'R')[:,30].astype(int)
    ix=pd.MultiIndex.from_arrays([sid,load(role,'time')[:,0]])
    assert ix.is_unique
    models=['M3','M4','M5','M6']
    tables=[]
    for h in [1,3,6]:
        cols=['station_id','issue_time_utc','paired',f'LightGBM_R_h{h}',f'obs_h{h}']
        cols+=[f'{m}_{s}_h{h}' for m in models for s in SEEDS]
        df=pd.read_parquet(p,columns=cols)
        df=df.loc[df.paired].copy()
        ticks=pd.DatetimeIndex(df.issue_time_utc).as_unit('ns').asi8
        q=pd.MultiIndex.from_arrays([df.station_id.map({s:i for i,s in enumerate(roster)}),ticks])
        j=ix.get_indexer(q)
        assert q.is_unique and (j>=0).all() and len(j)==440035
        y=load(role,'y')[j,h-1].astype('f8')
        vals={'R':get(role,'R',h,'amount')[j].astype('f8'),'SG':np.load(PACK/f'{role}_amount_h{h}.npy')[j].astype('f8')}
        np.testing.assert_allclose(y,df[f'obs_h{h}'],atol=1e-5,rtol=0)
        np.testing.assert_allclose(vals['R'],df[f'LightGBM_R_h{h}'],atol=1e-5,rtol=0)
        if h==1:
            vals['SGavg5']=np.load(PACK/'SGavg5.npy')[j]
        for m in models:
            vals[m]=df[[f'{m}_{s}_h{h}' for s in SEEDS]].to_numpy('f8').mean(1)
        day=(ticks+7*HOUR).astype('datetime64[ns]').astype('datetime64[D]').astype(int)
        day-=day.min()
        pools={w:blocks(day.max()+1,w) for w in [7,14]}
        for m,a in vals.items():
            e=(a-y)**2
            tables.append(dict(h=h,model=m,n=len(j),rmse=np.sqrt(e.mean()),mae=np.abs(a-y).mean(),
                         **interval(day,pools,(vals['M5']-y)**2,e)))
    pd.DataFrame(tables).to_csv(REPORT/'common56.csv',index=False)
    print(pd.DataFrame(tables).pivot(index='model',columns='h',values='rmse').round(5))

def main():
    lock=complete()
    result=[]; contrasts=[]
    for role,year in YEARS.items():
        verify_data(role)
        d=(load(role,'time')[:,0]+7*HOUR).astype('datetime64[ns]').astype('datetime64[D]').astype(int)
        d-=d.min()
        pools={w:blocks(d.max()+1,w) for w in [7,14]}
        sid=load(role,'R')[:,30].astype(int)
        x=features(role,'SG')
        for h in range(1,7):
            y=load(role,'y')[:,h-1].astype('f8')
            for task in ('amount','event'):
                model=lgb.Booster(model_file=str(sgpath(h,task)))
                a=prediction(model,x).astype('f8')
                if role=='reserved2025':
                    np.save(PACK/f'{role}_{task}_h{h}.npy',a)
                    if h==1 and task=='amount':
                        agg=sum(prediction(lgb.Booster(model_file=str(sgpath(h,task,s))),x).astype('f8') for s in SEEDS)/len(SEEDS)
                        np.save(PACK/'SGavg5.npy',agg)
                r=get(role,'R',h,task).astype('f8')
                target=y if task=='amount' else y>=5
                err=(a-target)**2; ref=(r-target)**2
                contrasts.append(dict(year=year,h=h,metric='RMSE' if task=='amount' else 'Brier',
                    wins=int((np.bincount(sid,weights=err-ref)<0).sum()),**interval(d,pools,ref,err,task=='amount')))
                if task=='amount':
                    rec=dict(year=year,h=h,n=len(y),R=np.sqrt(ref.mean()),SG=np.sqrt(err.mean()),R_MAE=np.abs(r-y).mean(),SG_MAE=np.abs(a-y).mean())
                else:
                    t=lock['models'][key('SG',h,task,17)]['cut']
                    result.append(dict(**rec,Brier_R=ref.mean(),Brier_SG=err.mean(),threshold=t,**event_summary(target,a>=t)))
        del x
        print(year,'scored',flush=True)
    pd.DataFrame(result).to_csv(REPORT/'SG_six.csv',index=False)
    pd.DataFrame(contrasts).to_csv(REPORT/'SG_paired.csv',index=False)
    save(REPORT/'SG_protocol.json',dict(**read(PACK/'plan.json'),**lock))
    cross_check()

if __name__=='__main__':
    main()
