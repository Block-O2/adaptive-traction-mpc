"""Local immutable evidence and queues. B16, Stage 5 and the older studies are read only."""
import hashlib, json, os, sys, time, shutil, subprocess
from pathlib import Path
import numpy as np

P=Path(__file__).resolve().parent
B,L,A,T=[P.parent/x for x in ('bl0_v1','bl1_v1','bl15_v1','bl2_v1')]
D=P.parent/'data'
S=D/'scores'
R=D/'runs'
C=D/'checkpoints'
PH=('OUTBOUND','HOLD','RETURN')
TRAIN=['D0','D1','D2','N0','N1','N2']
DEV=['U0','U1','U2']
ARMS=['B','R17v','Mild','three09','Phase','State']
NOISE=[0,678501,678502]
SEEDS=[33293,74021,93523]
TESTSEEDS=[170611,170631]
def read(p):
    return json.loads(Path(p).read_text(encoding='utf8').replace('@BL/',str(P.parent)+'/'))
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        while x:=f.read(1<<20):h.update(x)
    return h.hexdigest()
def js(obj):
    return json.dumps(obj,ensure_ascii=False,allow_nan=False,default=lambda x:x.tolist(),separators=(',',':'))
def create(path,v):
    with Path(path).open('x') as f:f.write(js(v)+'\n')
def once(p,obj):
    if p.exists():
        if read(p)!=json.loads(js(obj)):raise ValueError(f'cannot change frozen {p}')
    else:create(p,obj)
def log(**kw):
    row=js(dict(epoch=time.time(),**kw))
    print(time.strftime('%F %T'),row,flush=True)
    with (P/'logs/ledger.jsonl').open('a') as f:f.write(row+'\n')
def stamp():
    return {str(k.relative_to(P)):sha(k) for k in sorted(P.glob('*.py'))}
def case_key(h,noise):return h+'_'+str(noise)
def summary(n):return read(R/n/'metrics.json')
def base(h,noise):return 'B_'+case_key(h,noise)
def job(h='D0',noise=0,arm='B',split='qual',**kw):
    return dict(h=h,noise=noise,arm=arm,split=split,**kw)
def check():
    assert __debug__
    if (P/'STOP').exists():raise RuntimeError('operator pause')
    if time.time()-read(P/'protocol/budget.json')['start']>=48*3600-220:raise RuntimeError('wall limit')
    if shutil.disk_usage(D).free<6*2**30 or shutil.disk_usage(P).free<4*2**30:raise RuntimeError('disk pause')
def batch(jobs,width=3):
    todo=[]
    for n,j in jobs.items():
        if (R/n/'metrics.json').exists():
            assert read(R/n/'start.json')['job']==j
        else:todo.append(n)
    if not todo:return
    check()
    queue=P/'logs'/('batch_'+hashlib.sha256(js(jobs).encode()).hexdigest()[:16]+'.json')
    once(queue,jobs)
    import concurrent.futures
    from queue import Queue
    slots=Queue()
    for c in [2,4,6,8,10,12,14,16,18,20,22,24][:width]:slots.put(c)
    def launch(n):
        cpu=slots.get()
        try:
            check()
            j=jobs[n]
            assert Path(n).name==n
            if (R/n).exists():
                # Preserve interrupted attempts. Never relaunch a scored job.
                assert not (R/n/'metrics.json').exists()
                old=n+'__interrupted_'+str(time.time_ns())
                (R/n).rename(R/old)
                for f in S.glob(n+'.*'):f.rename(S/(old+f.name[len(n):]))
                log(interrupted=n,kept=old)
            cmd=['bash',str(B/'py'),'episode_n.py',str(queue),n]
            start=time.time()
            log(begin=n,cpu=cpu,cmd=cmd,split=j['split'],disk=shutil.disk_usage(D).free)
            with (P/'logs'/(n+'.log')).open('a') as f:
                ret=subprocess.run(cmd,cwd=P,env={**os.environ,'CPU':str(cpu)},stdout=f,stderr=subprocess.STDOUT)
            log(end=n,code=ret.returncode,seconds=time.time()-start,
                result=summary(n)['status'] if (R/n/'metrics.json').exists() else None)
            if ret.returncode:raise RuntimeError(n)
        finally:slots.put(cpu)
    with concurrent.futures.ThreadPoolExecutor(width) as ex:
        it=iter(todo)
        pending={ex.submit(launch,n) for n in list(todo)[:width]}
        for _ in range(len(pending)):next(it)
        while pending:
            completed,pending=concurrent.futures.wait(pending,return_when=concurrent.futures.FIRST_COMPLETED)
            for f in completed:f.result()
            for f in completed:
                if (n:=next(it,None)) is not None:pending.add(ex.submit(launch,n))
