"""Matched cold starts and deterministic, constraint-first, small-population evolution."""
import os,sys,time,json,hashlib,subprocess,shutil,itertools
from pathlib import Path
import numpy as np
P=Path(__file__).resolve().parent
A=P.parent/'bl15_v1'
sys.path.insert(0,str(A))
import metrics15 as m
from dataset_bl1 import read,js
DEV=['D0','D1','D2']
VAL=['U0','U1','U2']
R17=[3.2,.2,5.,-3.,0.,0.,0.,0.]
INIT=[
 [0.]*8,R17,[10,0,0,0,10,0,0,0],[5,.1,6,2,3,.2,-3,-5],
 [3.2,.2,5,-3,.35,.10,2,1],[3.2,.2,5,-3,0,0,4,3],
 [2.5,.1,4,-2,1,0,0,0],[3.2,.2,5,-3,.12,0,0,0]]
FEED=[[0]*4,[.25,0,0,0],[-.25,0,0,0],[0,2,0,0],[0,-2,0,0],
      [0,0,.16,0],[0,0,-.16,0],[0,0,0,2]]
def save(path,obj):
    with Path(path).open('x') as f:f.write(js(obj)+'\n')
def ensure(path,obj):
    if Path(path).exists():assert read(Path(path))==json.loads(js(obj))
    else:save(path,obj)
def audit(n,root=P):return read(root/'scores'/(n+'.audit.json'))
def events(n):return read(P/'runs'/n/'events.json')['events']
def log(obj):
    with (P/'logs/ledger.jsonl').open('a') as f:f.write(js(dict(epoch=time.time(),**obj))+'\n')
    print(time.strftime('%FT%T'),js(obj),flush=True)
def run_batch(q,names):
    assert 1<=len(names)<=3
    if shutil.disk_usage(P).free<15*1024**3:raise RuntimeError('disk pause')
    if time.time()-(P/'logs/start').stat().st_mtime>6*3600-180:raise RuntimeError('time budget')
    procs={}
    for script in ['episode.py','score.py']:
        for i,n in enumerate(names):
            if (P/'runs'/n/'lossless.json').exists():continue
            first=script=='episode.py'
            if first and (P/'runs'/n).exists():
                assert (P/'runs'/n/'result.json').exists()
                continue
            argv=['bash','../bl0_v1/py',script]+([str(q)] if first else [])+[n]
            cpu=str(2+2*i)
            log(dict(start=n,argv=argv,cpu=cpu,free=shutil.disk_usage(P).free))
            with (P/'logs'/n).open('a') as f:
                procs[n]=subprocess.Popen(argv,stdout=f,stderr=subprocess.STDOUT,env=dict(os.environ,CPU=cpu))
        codes={n:p.wait() for n,p in procs.items()}
        if codes:log(dict(end=script,codes=codes))
        assert not any(codes.values()),codes
        procs.clear()
def outcome(n,b):
    a=audit(n)
    row=dict(run=n,P0=bool(a['verified']),status=a['status'],reason=a.get('reason'))
    if not row['P0']:return row
    ph=a['phases']
    x=ph['TASK']
    v=0.
    for k in m.QUALITY+['fmean']:
        v+=np.maximum(0.,100.*(np.array(x[k])/b['TASK'][k]-1.)-(0. if k=='fmean' else 5.)).sum()
    ev=events(n)
    consecutive=any(u['gate']==w['gate']=='certified' and u['site'][0]==w['site'][0]=='R' for u,w in zip(ev,ev[1:]))
    return dict(**row,**m.compare(ph,b),violation=v,consecutive=consecutive,
                jf=x['jf'],jm=x['jm'],seconds=x['time'],ret=ph['RETURN']['fmean'],
                meanGain=100*(1-ph['RETURN']['fmean']/b['RETURN']['fmean']))
def summary(rows):
    if not all(r['P0'] for r in rows):return dict(P0=False,key=[2])
    mean=lambda k:float(np.mean([r[k] for r in rows]))
    ok={k:all(r[k] for r in rows) for k in ['Q0','Q5','Q10','consecutive']}
    v=sum(r['violation'] for r in rows)
    key=[0,0] if ok['Q5'] else [1,v]
    return dict(P0=True,**ok,key=key+[-mean('gain'),-mean('meanGain')],
                gain=mean('gain'),retGain=mean('meanGain'),violation=v)
def eligible(r):
    return r['P0'] and r['consecutive'] and (not r['name'].startswith('S') or any(r['x']))
def order(history):return sorted(filter(eligible,history),key=lambda r:r['key'])
def generate(group,i,history):
    rng=np.random.default_rng(26121400+i+100*(group=='S'))
    if i<8:return (INIT if group=='P' else FEED)[i],dict(kind='init')
    elite=order(history)
    if i==23:return elite[0]['x'],dict(kind='repeat',parent=elite[0]['name'])
    gen,j=divmod(i-8,5)
    elite=order(history[:8+5*gen])
    if group=='P':
        prior=np.array(R17)
        std=np.array([.32,.11,2.2,1.7,.22,.08,2.,1.5])
        direction=np.array([.18,0.,0.,0.,.22,0.,0.,0.])
        faster=np.array([0.,0.,2.,1.,0.,0.,3.,2.])
    else:
        prior=np.zeros(4)
        std=np.array([.22,1.8,.13,1.4])
        direction=np.array([-.15,0.,.15,0.])
        faster=np.array([0.,-1.5,0.,2.])
    a=np.array(elite[0]['x'],float)
    b=np.mean([r['x'] for r in elite[:3]],axis=0)
    radius=[1.,.52,.24][gen]
    z=rng.normal(size=len(a))
    x=[a+radius*direction,a+radius*faster,
       a+radius*std*z, .65*a+.35*b+radius*std*z,
       .5*(a+prior)+.4*radius*std*z][j]
    return x.tolist(),dict(kind='update',generation=gen+1,slot=j,elite=[r['name'] for r in elite[:3]],
        center=a,mean=b,step=std*radius,z=z,rng=rng.bit_generator.state)
def train(group,base=None):
    hist=[]
    for i in range(24):
        x,state=generate(group,i,hist)
        controller=dict(theta=x) if group=='P' else dict(theta=base['x'],phi=x)
        name=group+('%02d'%i)
        jobs={name+h:dict(controller=controller,human=h,split='train') for h in DEV}
        path='jobs/'+name+'.json'
        ensure(path,jobs)
        ensure('opt/'+name+'_before.json',state)
        run_batch(path,list(jobs))
        rows=[outcome(name+h,audit(h+'main',A)['phases']) for h in DEV]
        r=dict(name=name,x=x,controller=controller,rows=rows,**summary(rows))
        hist.append(r)
        ranked=order(hist)
        best=ranked[0]['name'] if ranked else None
        ensure('opt/'+name+'.json',dict(result=r,best=best,bestQ5=best if ranked and ranked[0]['Q5'] else None))
        log(dict(candidate=name,best=best,key=r['key'],x=x))
        if name=='P00' or name=='S00' or i==23:
            for h in DEV:
                old=audit(h+'main',A) if name=='P00' else audit((base['name'] if name=='S00' else state['parent'])+h)
                assert audit(name+h)['hashes']==old['hashes']
    ensure('protocol/'+group+'.json',order(hist[:23])[0])
    return order(hist[:23])[0]
def validation():
    policies=read(A/'protocol/policies.json')
    controls={k:dict(fixed=policies[v]) for k,v in [('B','B'),('R17v','alt25'),('three09','three09'),('seqMix','seqMix'),('Mild','fixedQ5')]}
    for g,k in [('P','Phase'),('S','State')]:
        controls[k]=read(P/'protocol'/(g+'.json'))['controller']
    return {k+h:dict(controller=ctrl,human=h,split='validation') for k,ctrl in controls.items() for h in VAL}
def freeze():
    ensure('protocol/validation.json',validation())
    files=['policy.py','episode.py','score.py','train.py','qualify.py','protocol/design.md','protocol/new.json','protocol/P.json','protocol/S.json','protocol/validation.json','protocol/train.sha256']
    with open('protocol/frozen.sha256','x') as f:subprocess.run(['sha256sum',*files],stdout=f,check=True)
    log(dict(frozen=hashlib.sha256(Path('protocol/frozen.sha256').read_bytes()).hexdigest()))
def main():
    subprocess.run(['sha256sum','--check','--quiet','protocol/train.sha256'],check=True)
    if sys.argv[1]=='train':
        assert not Path('protocol/frozen.sha256').exists()
        phase=train('P')
        train('S',phase)
        freeze()
    elif sys.argv[1]=='validate':
        subprocess.run(['sha256sum','--check','--quiet','protocol/frozen.sha256'],check=True)
        names=list(validation())
        for i in range(0,len(names),3):run_batch('protocol/validation.json',names[i:i+3])
        log(dict(done=True))
if __name__=='__main__':main()
