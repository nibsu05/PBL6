"""Retrospective S vs R with immutable hourly input snapshots. Never publish replay predictions."""
from pathlib import Path
import numpy as np
import pandas as pd
import lightgbm as lgb
from run_gauge_neighbors import (OUT, OLD, DATA, REPORT, read, sha, local_features, core_features, regional_features, key,
                                 distances, model_path, prediction, verify_freeze)

def main():
    import pyarrow.parquet as pq
    verify_freeze()
    geom=read(OUT/'geometry_private.json')
    stations=geom['stations']
    roster=read(OLD/'scaler.json')['roster']
    original=sha(OLD/'fit_manifest.json')
    source,=(DATA/'processed/station_hourly_era5_2026_11_17').glob('*.parquet')
    assert sha(source)==read(OUT/'plan.json')['sha17']
    pf=pq.ParquetFile(source)
    coords={}
    for i in range(pf.num_row_groups):
        g=pf.read_row_group(i,columns=['station_id','latitude','longitude'])
        coords[g.column(0)[0].as_py()]=[g.column(j)[0].as_py() for j in (1,2)]
    d=distances([coords[s] for s in stations])
    folder=DATA/'operational/station_map_web/hourly/issuances'
    root=[]; near=[]; region=[]; saved=[]; obs=[]; clocks=[]; issues=[]
    for p in sorted(folder.glob('*')):
        if not (p/'verification_private.json').exists(): continue
        i=read(p/'issuance.json')
        t=pd.Timestamp(i['issue_utc'])
        if t>=pd.Timestamp('2026-12-19T00:00:00+07:00'): continue
        f=read(p/'forecast_private.json')
        v=read(p/'verification_private.json')
        assert i['status']=='recorded' and i['source']=='modern'
        assert t<=pd.Timestamp(i['received_utc'])<=pd.Timestamp(i['recorded_utc'])<t+pd.Timedelta(minutes=15)
        assert pd.Timestamp(v['verified_utc'])>=t+pd.Timedelta(hours=6)
        assert i['issue_utc']==v['issue_utc']==f['issue_time']
        assert i['model_manifest_sha256']==original
        assert i['forecast_sha256']==v['forecast_sha256']==sha(p/'forecast_private.json')
        path=p/'inputs_private.parquet'
        assert i['input_sha256']==sha(path)
        x=pd.read_parquet(path).pivot(index='period_end_utc',columns='station_id',values='rain_mm')
        assert set(x.columns)==set(f['by_station'])==set(v['by_station'])
        assert x.index.as_unit('ns').equals(pd.date_range(end=t,periods=24,freq='h').as_unit('ns'))
        assert x.notna().all().all() and x.ge(0).all().all()
        rain=x.reindex(columns=stations).to_numpy('f4')
        month=x.index.tz_convert('Asia/Ho_Chi_Minh').month.to_numpy('f4')
        index=np.array([23])
        totals=summary_for_snapshots(rain)
        for j,s in enumerate(stations):
            if s not in x: continue
            root.append(core_features(rain[:,j],index,month,roster.index(s))[0])
            near.append(local_features(rain,index,np.array(geom['neighbors'][j],dtype=int),d[j])[0])
            region.append(totals[j])
            saved.append(f['by_station'][s]['forecasts']['LightGBM_R'])
            obs.append(v['by_station'][s])
            clocks.append(t)
        issues.append(dict(utc=str(t),input_sha256=i['input_sha256'],forecast_sha256=i['forecast_sha256'],
                           verification_sha256=sha(p/'verification_private.json')))
    assert len(set(clocks))==len(issues)
    pd.DataFrame(issues).to_csv(OUT/'replay_issues_private.csv',index=False)
    y=np.asarray(obs,dtype='f8')
    truth=np.isfinite(y).all(1)
    sets={'R':np.array(root),'S':np.column_stack([np.array(root),np.array(near)])}
    rows=[]
    scale_rows=[]
    if (OUT/'scales/freeze.json').is_file():
        from compare_gauge_scales import path_for
        scales=read(OUT/'scales/freeze.json')
        assert scales['base']==sha(OUT/'freeze.json')
        sets.update(G=np.column_stack([np.array(root),np.array(region)]).astype('f4'),
                    SG=np.column_stack([sets['S'],np.array(region)]).astype('f4'))
    extended_lock=OUT/'complete/freeze.json'
    if extended_lock.exists():
        from complete_gauge_nowcast import sgpath
        sglock=read(extended_lock)
    for h in range(1,7):
        vals={m:prediction(lgb.Booster(model_file=str(model_path(m,h,'amount',17))),sets[m]).astype('f8') for m in ('R','S')}
        np.testing.assert_allclose(vals['R'],np.array(saved)[:,h-1],atol=.00051,rtol=0)
        y0=y[truth,h-1]
        rec=dict(h=h,issues=len(issues),n_raw=len(y),n=len(y0),n5=int((y0>=5).sum()),peak=y0.max(),
                 first=str(min(clocks)),last=str(max(clocks)))
        for m,a in vals.items():
            rec['RMSE_'+m]=float(np.sqrt(np.mean((a[truth]-y0)**2)))
            rec['MAE_'+m]=float(np.abs(a[truth]-y0).mean())
        rows.append(rec)
        if 'SG' in sets and (h<=2 or extended_lock.exists()):
            extended=rec.copy()
            for m in (('G','SG') if h<=2 else ('SG',)):
                job=(m,h,'amount',17)
                model=path_for(job) if h<=2 else sgpath(h,'amount')
                assert sha(model)==(scales if h<=2 else sglock)['models'][key(*job)]['sha256']
                a=prediction(lgb.Booster(model_file=str(model)),sets[m]).astype('f8')
                extended['RMSE_'+m]=float(np.sqrt(np.mean((a[truth]-y0)**2)))
                extended['MAE_'+m]=float(np.abs(a[truth]-y0).mean())
            scale_rows.append(extended)
    REPORT.mkdir(exist_ok=True,parents=True)
    pd.DataFrame(rows).to_csv(REPORT/'replay.csv',index=False)
    if scale_rows:
        pd.DataFrame(scale_rows).to_csv(REPORT/'replay_scales.csv',index=False)
    print(pd.DataFrame(rows).drop(columns=['first','last']).round(5).to_string(index=False))

def summary_for_snapshots(rain):
    return [regional_features(rain,np.array([23]),s)[0] for s in range(rain.shape[1])]

if __name__=='__main__':
    main()
