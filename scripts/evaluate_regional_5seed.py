"""Score frozen regional models. --check-cal tests only the pilot on 2023."""
import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import torch

import train_regional_5seed as tr
from prepare_regional_5seed import OUT, SEEDS, H, digest, save, RAW

BASE = OUT.parent / 'station_nowcast_2026_11_24'
DEST = OUT / 'scores'
MODELS = ['M2', 'M3', 'M4', 'M5', 'M6']
REF = ['Persistence', 'LightGBM_R']
PAIRS = [('M5','M4'), ('M4','M3'), ('M3','M2'), ('M6','M5'), ('M5','LightGBM_R')]


def verify():
    lock = json.loads((OUT/'train_lock.json').read_text(encoding='utf8'))
    frozen = json.loads((OUT/'freeze.json').read_text(encoding='utf8'))
    checks = [(Path(tr.__file__), lock['code']), (OUT/'protocol.json', lock['protocol']),
              (Path(__file__).with_name('prepare_regional_5seed.py'), tr.PROTOCOL['preparation_sha256']),
              (RAW, tr.PROTOCOL['raw_sha256'])]
    if set(frozen) != set(lock['jobs']) or len(frozen) != 130:
        raise ValueError('Incomplete model set')
    checks += [(OUT/(k+'.pt'), sha) for k,sha in frozen.items()]
    checks += [(OUT/(k+'.npz'), v['sha256']) for k,v in tr.GROUPS.items()]
    for path,sha in checks:
        if digest(path) != sha:
            raise ValueError(f'Hash mismatch {path}')


@torch.inference_mode()
def infer(data, m, c, seed, split, offset):
    shared = m in ('M2','M3')
    name = tr.jobname(m, 'global' if shared else c, seed)
    state = torch.load(OUT/(name+'.pt'), weights_only=True, map_location='cpu')
    if state['name'] != name:
        raise ValueError(name)
    n = sum(len(g['stations']) for g in tr.GROUPS.values()) if shared else data.n
    model = tr.Forecast(m, n)
    model.load_state_dict(state['weights'])
    model.to(tr.DEVICE).eval()
    values = []
    score = 0.
    for x,idx,y in data.batches(split):
        # For the shared encoders each station is independent of its neighbours.
        pred = model(x, idx+offset if shared else idx)
        if split == 'cal':
            score += tr.loss(pred,y).item()*len(x)
        values.append(pred.cpu().numpy())
    pred = np.concatenate(values)
    if not np.isfinite(pred).all() or pred.min()<0:
        raise ValueError(name)
    if split=='cal':
        val = score/len(pred)
        print(name, split, pred.shape, 'recomputed',val,'expected',state['best_val'])
        if not math.isclose(val,state['best_val'],abs_tol=1e-4):
            raise ValueError('Cannot reproduce pilot')
    return pred.reshape(-1,3)


def frame(c,split):
    with np.load(OUT/(c+'.npz')) as a:
        idx,ids = a[split],a['ids']
        time = np.repeat(a['time'][idx],len(ids))
        data = pd.DataFrame({'station_id':np.tile(ids,len(idx)), 'cluster':c,
                             'issue_time_utc':pd.to_datetime(time,unit='ns',utc=True)})
        data[[f'obs_h{h}' for h in H]] = a['y'][idx].reshape(-1,3)
    return data


def match(df,split):
    keys = ['station_id','issue_time_utc']
    obs = [f'obs_h{h}' for h in H]
    old = pd.read_parquet(BASE/f'predictions_{split}.parquet',
                          columns=keys+obs+[f'{r}_h{h}' for r in REF for h in H])
    old['issue_time_utc'] = pd.to_datetime(old.issue_time_utc, utc=True).astype('datetime64[ns, UTC]')
    joined = df.merge(old,on=keys,how='left',suffixes=('','_old'),validate='1:1',indicator=True)
    both = joined.pop('_merge') == 'both'
    if not both.any():
        raise ValueError('No matching rows')
    for col in obs:
        np.testing.assert_allclose(joined[col][both],joined.pop(col+'_old')[both],rtol=0,atol=1.e-5)
    joined['paired'] = both
    return joined


def predictions(split):
    blocks = []
    offset = 0
    for c,meta in tr.GROUPS.items():
        block = frame(c,split)
        for m in MODELS:
            samples = tr.Samples(m,c,[split])
            for s in SEEDS:
                pred = infer(samples,m,c,s,split,offset)
                block[[f'{m}_{s}_h{h}' for h in H]] = pred
            del samples
        offset += len(meta['stations'])
        blocks.append(block)
        print(split,c,len(block),flush=True)
    return match(pd.concat(blocks,ignore_index=True),split)


def ratio(a,b):
    return a/b if b else np.nan


def metrics(y,p):
    if not np.isfinite(y+p).all():
        raise ValueError('Nonfinite prediction/observation')
    d = p-y
    row = dict(n=len(y),rmse=np.sqrt(np.mean(d*d)),mae=np.mean(abs(d)),bias=d.mean())
    for threshold in (1,5):
        wet, alarm = y>=threshold, p>=threshold
        hits = int((wet&alarm).sum())
        misses, false = int(wet.sum())-hits, int(alarm.sum())-hits
        values = dict(hits=hits,misses=misses,false=false,pod=ratio(hits,hits+misses),
                      far=ratio(false,hits+false),csi=ratio(hits,hits+misses+false))
        row.update({k+str(threshold):v for k,v in values.items()})
    return row


def blocks(df):
    dates = (df.issue_time_utc.dt.tz_convert('Asia/Ho_Chi_Minh').dt.tz_localize(None)
             .dt.normalize())
    day = (dates-dates.min()).dt.days.to_numpy()
    nd = int(day.max()+1)
    pools = {}
    for size in [7,14]:
        rng = np.random.default_rng(20261218+size)
        starts = rng.integers(nd,size=(5000,math.ceil(nd/size)))
        pool = np.zeros((len(starts),nd),dtype='int16')
        # Circular moving blocks, keep all stations from each issue day together.
        for i,row in enumerate(starts):
            ids = (row[:,None]+np.arange(size)).ravel()[:nd]%nd
            pool[i] = np.bincount(ids,minlength=nd)
        pools[size] = pool.astype('float64')
    return day,pools


def score(df,folder):
    rows,ci = [],[]
    for scope,sub in [('all',df),('paired',df[df.paired])]:
        day,pools = blocks(sub)
        counts = np.bincount(day)
        denom = {size:pool@counts for size,pool in pools.items()}
        for h in H:
            y = sub[f'obs_h{h}'].to_numpy('float64')
            sse = {}
            for m in MODELS + (REF if scope=='paired' else []):
                if m in MODELS:
                    x = sub[[f'{m}_{s}_h{h}' for s in SEEDS]].to_numpy('float64')
                    for s,p in zip(SEEDS,x.T):
                        rows.append(dict(scope=scope,h=h,model=m,run=str(s),**metrics(y,p)))
                    p = x.mean(axis=1)
                    run = 'ensemble'
                else:
                    p = sub[f'{m}_h{h}'].to_numpy('float64')
                    run = 'reference'
                rows.append(dict(scope=scope,h=h,model=m,run=run,**metrics(y,p)))
                sse[m] = np.bincount(day,weights=(y-p)**2)
            for size,pool in pools.items():
                sims = {m:np.sqrt((pool@v)/denom[size]) for m,v in sse.items()}
                for a,b in PAIRS:
                    if b not in sims:
                        continue
                    lo,hi = np.quantile(sims[a]-sims[b],[.025,.975])
                    delta = (np.sqrt(sse[a].sum())-np.sqrt(sse[b].sum()))/np.sqrt(len(y))
                    ci.append(dict(scope=scope,h=h,comparison=a+'-'+b,days=size,n=len(y),
                                   delta_rmse=delta,low=lo,high=hi))
    scores = pd.DataFrame(rows)
    intervals = pd.DataFrame(ci)
    scores.to_csv(folder/'scores.csv',index=False)
    intervals.to_csv(folder/'paired_blocks.csv',index=False)
    seed = scores[scores.run.isin(list(map(str,SEEDS)))]
    summary = seed.groupby(['scope','h','model'])[['rmse','mae','pod5','far5','csi5']].agg(['mean','std'])
    summary.columns = ['_'.join(c) for c in summary.columns]
    summary.to_csv(folder/'seed_summary.csv')
    df.groupby('cluster').paired.agg(['size','sum']).to_csv(folder/'coverage.csv')
    lines = ['# So sánh theo trạm · '+folder.name,'',
             f'Toàn bộ {len(df):,} mẫu. Giao với dự báo cũ {df.paired.sum():,} mẫu có cùng trạm, mốc và nhãn.',
             'Các mạng dùng trung bình dự báo 5 seed. Bảng riêng seed_summary.csv dùng trung bình và độ lệch chuẩn mẫu của chỉ số từng seed.',
             'Năm 2025 đã được xem trong nghiên cứu trước. Đây là đánh giá hồi cứu.','',
             '## Kiểm tra chính trên phần giao · Giờ 3','']
    for r in intervals.query("scope=='paired' and h==3 and comparison=='M5-M4'").itertuples():
        lines.append(f'- RMSE M5 trừ M4 {r.delta_rmse:+.4f} mm, khoảng 95% [{r.low:+.4f}, {r.high:+.4f}] với khối {r.days} ngày.')
    lines += ['','Giá trị âm nghiêng về M5. Nếu khoảng chứa 0 thì bằng chứng còn bất định. Lấy mẫu lại 5.000 lần theo khối ngày phát Việt Nam, giữ các trạm cùng ngày, có vòng lại đầu chuỗi. Khoảng này có điều kiện trên các mô hình đã học.','',
              '## So sánh cùng mẫu','', '| Hạn | Mô hình | RMSE | MAE | POD 5 | FAR 5 | CSI 5 |',
              '|---:|---|---:|---:|---:|---:|---:|']
    for r in scores.query("scope=='paired' and run in ['ensemble','reference']").itertuples():
        lines.append(f'| {r.h} | {r.model} | {r.rmse:.4f} | {r.mae:.4f} | {r.pod5:.3f} | {r.far5:.3f} | {r.csi5:.3f} |')
    (folder/'KET_QUA.md').write_text('\n'.join(lines)+'\n',encoding='utf8')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check-cal',action='store_true')
    if parser.parse_args().check_cal:
        tr.DEVICE = 'cpu'
        infer(tr.Samples('M5','CL02',['cal']),'M5','CL02',7,'cal',0)
        return
    verify()
    for split in ('dev','reserved2025'):
        folder = DEST/split
        folder.mkdir(exist_ok=True,parents=True)
        df = predictions(split)
        df.to_parquet(folder/'predictions_private.parquet',index=False,compression='zstd')
        score(df,folder)
        print((folder/'KET_QUA.md').read_text(encoding='utf8'),flush=True)
        del df
    save(DEST/'complete.json',dict(time=tr.clock(),freeze=digest(OUT/'freeze.json'),
         script=digest(Path(__file__)),baselines={s:digest(BASE/f'predictions_{s}.parquet')
                                                for s in ('dev','reserved2025')}))


if __name__ == '__main__':
    main()
