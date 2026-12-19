"""Fit the Vrain-only variant of M5 without modifying the regional E0 artifacts."""
import os
os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
import argparse
import json
from pathlib import Path
import time
import numpy as np
import torch
from torch import nn
import train_regional_5seed as base
from prepare_regional_5seed import save, digest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = base.OUT
OUT = SOURCE.parent / "m5_vrain_2026_12_19"
COLS = [base.PROTOCOL["features"].index(s) for s in ("rain_mm", "delta_rain", "month")]
SEEDS = [7, 17, 29, 42, 2024]
JOBS = [(c,s) for s in SEEDS for c in base.ORDER]
PROTOCOL = dict(
    name="M5-Vrain", parent=digest(SOURCE/"protocol.json"),
    input_features=["rain_mm","delta_rain","month"], history=12, context_hours=13, leads=[1,3,6],
    objective="Tweedie p=1.2", hidden=128, bidirectional=True, attention=32, embedding=16,
    splits="Original train (2021-2022) and validation (2023) windows and scaling. No ERA5 at inference.",
    deployment="Only complete clusters and complete gauge histories. Never impute missing precipitation.",
    evaluation="Retrospective paired 2024 and 2025. CSI at 1 and 5 mm/h by lead, RMSE, MAE, POD, FAR. Compare M5 E0, R, SG.",
    seeds=SEEDS, epochs=30, patience=8, batch=256, lr=0.001, min_lr=1e-6,
    clusters={c:v["stations"] for c,v in base.GROUPS.items()})


class Model(base.Forecast):
    def __init__(self,n):
        super().__init__("M5",n)
        self.encoder=nn.LSTM(3,128,bidirectional=True,batch_first=True)


def dataset(c,device):
    with np.load(SOURCE/(c+".npz")) as data:
        assert data["ids"].tolist()==PROTOCOL["clusters"][c]
        end=int(data["cal"][-1])+1
        x=torch.as_tensor(data["x"][:end,:,COLS].copy(),device=device)
        y=torch.as_tensor(data["y"][:end],device=device)
        idx={k:torch.as_tensor(data[k],device=device) for k in ("train","cal")}
        ids=torch.arange(x.shape[1],device=device)[None,:]
        # x.unfold -> [t,station,feature,hour], keep only the past 12 hours.
        windows=x.unfold(0,12,1).transpose(-1,-2)
        parts={k:(windows[v-11].contiguous(),y[v].contiguous()) for k,v in idx.items()}
        for a,b in parts.values():
            assert torch.isfinite(a).all() and torch.isfinite(b).all()
        return ids,parts


def fit(c,seed,number):
    name=f"M5V_{c}_{seed}"
    path=OUT/(name+".pt")
    if path.is_file():return
    torch.manual_seed(seed)
    rng=torch.Generator(device="cuda").manual_seed(seed)
    ids,parts=dataset(c,"cuda")
    x,y=parts["train"]
    val,target=parts["cal"]
    net=Model(ids.shape[1]).cuda()
    opt=torch.optim.Adam(net.parameters(),lr=.001,eps=1e-7,fused=True)
    best=float("inf")
    best_epoch=0
    hist=[]
    start=time.monotonic()
    for epoch in range(1,31):
        net.train()
        batches=torch.randperm(len(x),generator=rng,device=x.device).split(256)
        for ix in batches:
            opt.zero_grad(set_to_none=True)
            err=base.loss(net(x[ix],ids),y[ix])
            err.backward()
            opt.step()
        net.eval()
        with torch.inference_mode():
            total=torch.zeros((),device=x.device)
            for a,b in zip(val.split(512),target.split(512)):
                total+=len(a)*base.loss(net(a,ids),b)
            score=float(total)/len(val)
        if not np.isfinite(score):raise ValueError("Nonfinite calibration loss")
        hist.append(dict(epoch=epoch,cal_loss=score,lr=opt.param_groups[0]["lr"]))
        if score<best:
            best,best_epoch=score,epoch
            weights={k:v.detach().cpu().clone() for k,v in net.state_dict().items()}
        elif epoch-best_epoch==4:
            for group in opt.param_groups:group["lr"]*=.5
        save(OUT/"progress.json",dict(job=name,completed=number,total=len(JOBS),epoch=epoch,
                                      best_epoch=best_epoch,time=base.clock(),seconds=round(time.monotonic()-start,1)))
        if epoch-best_epoch>=8:break
    base.dump(path,dict(name=name,history=hist,best_epoch=best_epoch,best_val=best,weights=weights))
    print(base.clock(),name,number+1,len(JOBS),best_epoch,round(time.monotonic()-start,1),flush=True)


def main():
    import msvcrt
    OUT.mkdir(exist_ok=True,parents=True)
    guard=(OUT/"train.lock").open("a+b")
    msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
    protocol=OUT/"protocol.json"
    contract=dict(**PROTOCOL,source=digest(Path(__file__)),architecture=digest(Path(base.__file__)),
                  torch=str(torch.__version__))
    if protocol.exists():
        assert json.loads(protocol.read_text(encoding="utf8"))==contract
    else:save(protocol,contract)
    for c,info in base.GROUPS.items():
        assert digest(SOURCE/(c+".npz"))==info["sha256"]
    print(base.clock(),torch.cuda.get_device_name(),len(JOBS),"fits",flush=True)
    for i,(c,s) in enumerate(JOBS):
        fit(c,s,i)
        if (OUT/"pause.flag").exists():return
    save(OUT/"frozen.json",{p.name:digest(p) for p in [OUT/f"M5V_{c}_{s}.pt" for c,s in JOBS]})
    save(OUT/"progress.json",dict(job="frozen",completed=len(JOBS),total=len(JOBS),time=base.clock()))


if __name__=="__main__":
    main()
