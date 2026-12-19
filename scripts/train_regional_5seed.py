"""Train the locked 5-seed station experiment. Resume at the last completed epoch."""
import os
os.environ.setdefault('CUBLAS_WORKSPACE_CONFIG',':4096:8')
import time, json, sys, math, random, datetime, gc
from pathlib import Path
import numpy as np
import torch
from torch import nn
from prepare_regional_5seed import OUT, digest, save, SEEDS

DEVICE='cuda'
torch.set_num_threads(2)
torch.backends.cudnn.benchmark=False
torch.backends.cudnn.deterministic=True
torch.backends.cuda.matmul.allow_tf32=False
PROTOCOL=json.loads((OUT/'protocol.json').read_text(encoding='utf8'))
GROUPS=PROTOCOL['clusters']
ORDER=sorted(GROUPS,key=lambda c:-len(GROUPS[c]['stations']))
JOBS=[(m,c,s) for s in SEEDS for c in ORDER for m in ['M5','M4']]
JOBS+=[(m,'global',s) for s in SEEDS for m in ['M3','M2']]
JOBS+=[('M6',c,s) for s in SEEDS for c in ORDER]
def clock():return datetime.datetime.now().astimezone().isoformat(timespec='seconds')
def jobname(m,c,s):return f'{m}_{c}_{s}'
def dump(path,obj):
    tmp=path.with_suffix('.part')
    torch.save(obj,tmp)
    tmp.replace(path)

class Forecast(nn.Module):
    def __init__(self,m,n):
        super().__init__()
        self.attention=m in ('M5','M6')
        self.gru=m=='M2'
        # M2 and M3 use the same hidden width and two directions.
        self.encoder=(nn.GRU if self.gru else nn.LSTM)(13 if m=='M6' else 11,128,bidirectional=True,batch_first=True)
        self.emb=nn.Embedding(n,16)
        nn.init.xavier_uniform_(self.emb.weight)
        if self.attention:
            self.qkv=nn.Linear(256,96,bias=False)
            for p in self.qkv.weight.chunk(3): nn.init.xavier_uniform_(p)
        self.head=nn.Sequential(nn.Dropout(.2),nn.Linear(304 if self.attention else 272,32),nn.ReLU(),nn.Dropout(.2),nn.Linear(32,3),nn.Softplus())
    def forward(self,x,ids):
        b,s,l,f=x.shape
        _,state=self.encoder(x.reshape(b*s,l,f))
        h=(state if self.gru else state[0]).transpose(0,1).reshape(b,s,256)
        parts=[h]
        if self.attention:
            q,k,v=self.qkv(h).chunk(3,-1)
            weights=((q@k.transpose(1,2))/math.sqrt(32)).softmax(-1)
            parts.append(weights@v)
        parts.append(self.emb(ids).expand(b,s,16))
        return self.head(torch.cat(parts,dim=-1))

def loss(yhat,y):
    mu=yhat.clamp_min(1e-6)
    return 2*(-y.pow(.8)/.16+5*y*mu.pow(-.2)+mu.pow(.8)/.8).mean()

class Samples:
    """Station-major time axis on device. Materialize only the current batch."""
    def __init__(self,m,c,splits):
        self.global_net=c=='global'
        self.batch=1792 if self.global_net else 256
        self.f=13 if m=='M6' else 11
        self.offsets=torch.arange(-11,1,device=DEVICE)
        groups=list(GROUPS) if self.global_net else [c]
        self.n=sum(len(GROUPS[g]['stations']) for g in groups)
        self.indices={k:[] for k in splits}
        start=0
        for g in groups:
            with np.load(OUT/(g+'.npz')) as d:
                assert d['ids'].tolist()==GROUPS[g]['stations']
                n=len(d['ids'])
                end=max(int(d[k][-1]) for k in splits)+1
                # Keep same length for every station. No dev/test GPU data during fit.
                length={'cal':27000,'dev':36000,'reserved2025':45000}[splits[-1]]
                assert end<=length
                if not start:
                    self.x=torch.empty(self.n,length,self.f,device=DEVICE)
                    self.y=torch.empty(self.n,length,3,device=DEVICE)
                for key,tensor in [('x',self.x),('y',self.y)]:
                    a=d[key][:end,:,:tensor.shape[2]].transpose(1,0,2).copy()
                    tensor[start:start+n,:end].copy_(torch.from_numpy(a))
                for k in splits:
                    ix=d[k]
                    if self.global_net:
                        ix=(ix[:,None]+length*np.arange(start,start+n)).ravel()
                    self.indices[k].append(ix)
                start+=n
        self.indices={k:torch.as_tensor(np.concatenate(v),device=DEVICE) for k,v in self.indices.items()}
        self.ids=torch.arange(self.n,device=DEVICE)
    def batches(self,k,shuffle=False,gen=None):
        pool=self.indices[k]
        if shuffle:
            pool=pool[torch.randperm(len(pool),generator=gen,device=DEVICE)]
        for positions in pool.split(self.batch):
            if self.global_net:
                ids=(positions//self.x.shape[1])[:,None]
                ends=positions%self.x.shape[1]
            else:
                ids=self.ids[None,:]
                ends=positions
            t=ends[:,None]+self.offsets
            yield self.x[ids[:,:,None],t[:,None,:]],ids,self.y[ids,ends[:,None]]

def fit(job,number):
    m,c,seed=job
    stem=jobname(*job)
    path=OUT/(stem+'.pt')
    state_file=OUT/'resume.pt'
    if path.exists():return
    random.seed(seed);np.random.seed(seed);torch.manual_seed(seed)
    gen=torch.Generator(device=DEVICE).manual_seed(seed)
    data=Samples(m,c,['train','cal'])
    model=Forecast(m,data.n).to(DEVICE)
    opt=torch.optim.Adam(model.parameters(),lr=.001,eps=1e-7)
    hist=[]; best=float('inf'); best_step=0; best_weights=None
    if state_file.exists():
        state=torch.load(state_file,map_location='cpu',weights_only=True)
        if state['name']==stem:
            model.load_state_dict(state['net'])
            opt.load_state_dict(state['opt'])
            hist,best,best_step,best_weights=state['best']
            gen.set_state(state['generator'])
            torch.cuda.set_rng_state(state['rng'])
    for epoch in range(len(hist)+1,31):
        if epoch-1-best_step>=8:break
        begin=time.monotonic()
        model.train()
        train_sum=torch.zeros((),device=DEVICE)
        for x,idx,y in data.batches('train',True,gen):
            opt.zero_grad(set_to_none=True)
            err=loss(model(x,idx),y)
            err.backward()
            opt.step()
            train_sum+=err.detach()*len(x)
        model.eval()
        with torch.no_grad():
            val_sum=torch.zeros((),device=DEVICE)
            for x,idx,y in data.batches('cal'):
                val_sum+=loss(model(x,idx),y)*len(x)
        tr=float(train_sum)/len(data.indices['train'])
        val=float(val_sum)/len(data.indices['cal'])
        if not math.isfinite(tr+val):raise ValueError(stem+' nonfinite')
        hist.append(dict(epoch=epoch,seconds=round(time.monotonic()-begin,3),train=tr,val=val,lr=opt.param_groups[0]['lr']))
        if val<best:
            best=val;best_step=epoch
            best_weights={k:v.detach().cpu().clone() for k,v in model.state_dict().items()}
        elif epoch-best_step==4:
            for group in opt.param_groups:group['lr']=max(1e-6,group['lr']*.5)
        dump(state_file,dict(name=stem,net=model.state_dict(),opt=opt.state_dict(),best=(hist,best,best_step,best_weights),generator=gen.get_state(),rng=torch.cuda.get_rng_state()))
        save(OUT/'progress.json',dict(time=clock(),completed=number,total=len(JOBS),job=stem,best_epoch=best_step,**hist[-1]))
    assert best_weights is not None
    result=dict(name=stem,history=hist,best_epoch=best_step,best_val=best,params=sum(p.numel() for p in model.parameters()),seconds=round(sum(a['seconds'] for a in hist),2),time=clock())
    dump(path,dict(**result,weights=best_weights))
    print(f'{number+1}/{len(JOBS)}',stem,result['time'],len(hist),best_step,round(best,5),result['seconds'],flush=True)

def main():
    import msvcrt
    lock=(OUT/'writer.lock').open('a+b')
    lock.seek(0)
    msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    assert len(JOBS)==130 and PROTOCOL['seeds']==SEEDS
    setup=dict(code=digest(Path(__file__)),protocol=digest(OUT/'protocol.json'),torch=str(torch.__version__),gpu=torch.cuda.get_device_name(),jobs=list(map(lambda j:jobname(*j),JOBS)))
    for c,meta in GROUPS.items():assert digest(OUT/(c+'.npz'))==meta['sha256']
    config=OUT/'train_lock.json'
    if config.exists():assert setup==json.loads(config.read_text(encoding='utf8'))
    else:save(config,setup)
    for i,job in enumerate(JOBS):
        fit(job,i)
        if '--pilot' in sys.argv:return
        if (OUT/'pause.flag').exists():return
    save(OUT/'freeze.json',{s:digest(OUT/(s+'.pt')) for s in setup['jobs']})
    save(OUT/'progress.json',dict(time=clock(),completed=len(JOBS),total=len(JOBS),job='frozen'))
if __name__=='__main__':main()
