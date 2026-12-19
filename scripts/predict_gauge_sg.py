"""Predict from a QC'ed single-channel Vrain hourly table. Standalone research tool, no network."""
import argparse
from pathlib import Path
import numpy as np
import pandas as pd
import lightgbm as lgb
from run_gauge_neighbors import (OUT, read, sha, core_features, regional_features, local_features,
                                 key, prediction)

def inputs(data,issue,layout):
    t=pd.Timestamp(issue)
    if t.tzinfo is None or t!=t.floor('h'):
        raise ValueError('Use an exact hour including a UTC offset')
    t=t.tz_convert('UTC')
    times=pd.date_range(end=t,periods=24,freq='h')
    stamps=pd.DatetimeIndex(data.period_end_utc)
    if stamps.tz is None:
        raise ValueError('Input period_end_utc requires a time zone')
    data=data.loc[stamps.isin(times),['station_id','period_end_utc','rain_mm']].copy()
    data['period_end_utc']=pd.to_datetime(data.period_end_utc,utc=True)
    if data.duplicated(['station_id','period_end_utc']).any():
        raise ValueError('Duplicate gauge and time')
    roster=layout['stations']
    frame=data.pivot(index='period_end_utc',columns='station_id',values='rain_mm')
    rain=frame.reindex(index=times,columns=roster).to_numpy('f4',copy=True)
    rain[~np.isfinite(rain)|(rain<0)]=np.nan
    month=times.tz_convert('Asia/Ho_Chi_Minh').month.to_numpy('f4')
    rows=[]; meta=[]
    for j,s in enumerate(roster):
        if np.isnan(rain[:,j]).any(): continue
        idx=np.array([23])
        ids=np.asarray(layout['neighbors'][j],dtype=int)
        if j in ids: raise ValueError('Station included among its own neighbors')
        dist=np.full(len(roster),np.inf)
        dist[ids]=layout['distance_km'][j]
        core=core_features(rain[:,j],idx,month,layout['station_numbers'][j])
        close=local_features(rain,idx,ids,dist)
        region=regional_features(rain,idx,j)
        rows.append(np.column_stack((core,close,region)).astype('f4')[0])
        meta.append(dict(station_id=s,issue_utc=t,local_count=int(close[0,8]),other_count=int(region[0,0])))
    if not rows: raise ValueError('No eligible target with 24 complete hours')
    return np.stack(rows),pd.DataFrame(meta)

def forecast(data,issue,bundle):
    layout=read(bundle/'layout.json')
    x,meta=inputs(data,issue,layout)
    results=[]
    for h in range(1,7):
        rec=meta.copy()
        rec['lead_hour']=h
        rec['target_end_utc']=rec.issue_utc+pd.Timedelta(hours=h)
        for task,col in [('amount','rain_forecast_mm'),('event','probability_ge5mm')]:
            name=key('SG',h,task,17)
            path=bundle/(name+'.txt')
            spec=layout['models'][name]
            if sha(path)!=spec['sha256']: raise ValueError('Incorrect model file')
            rec[col]=prediction(lgb.Booster(model_file=str(path)),x)
            if task=='event':
                rec['threshold_2023']=spec['cut']
                rec['research_flag']=rec[col].astype('f8')>=spec['cut']
        results.append(rec)
    return pd.concat(results,ignore_index=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input',type=Path)
    parser.add_argument('--issue',required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--bundle',type=Path)
    args=parser.parse_args()
    bundle=Path(__file__).resolve().parent/'models'
    if not bundle.is_dir(): bundle=OUT/'models'
    frame=pd.read_parquet(args.input,columns=['station_id','period_end_utc','rain_mm'])
    values=forecast(frame,args.issue,args.bundle or bundle)
    values.to_csv(args.out,index=False,mode='x',encoding='utf-8-sig')
    print('Research replay only.',values.station_id.nunique(),'stations,',len(values),'rows.')

if __name__=='__main__':
    main()
