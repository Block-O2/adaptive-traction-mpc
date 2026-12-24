"""Offline scoring only. Never imported by the listener or controller."""
from matrix import *
from series import study
from continuous import Learner,snapshot,Snapshot,margin,DT,H0,B0
from mechanics import design
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import sys,time,os,shutil
p=study()
a=np.random.default_rng(590463)
x=a.uniform(15,108,3072)
q=np.deg2rad(np.c_[x,np.clip(x+a.uniform(-33,24,len(x)),8,116)])
Y=design(q,a.uniform(-.7,.7,q.shape),a.uniform(-1.35,1.35,q.shape)).reshape(-1,11)
G=Y.T@Y/len(q)
def E(d):return np.sqrt(np.maximum(0.,np.sum((d@G)*d,axis=-1)))
def physical(d,j,k):
    z=read(d/'evaluation.json')
    b=np.array(z['beta'])
    true=np.tile(b,(len(k),1))
    if 'change' in j:
        t,w,*v=j['change']
        c=np.clip((k*DT-t)/w,0,1)
        true[:,5:]+=np.outer(c*c*(3-2*c),np.r_[v[:2],np.array(v[:2])*z['rest'],v[2:]])
    return true,np.array(z['H'])
def assess(args):
    name,fresh=args
    inject=next((s for s in p['inject'] if s['run']==name),None)
    base=inject['base'] if inject else name
    j=p['jobs'][base]
    d=Path('runs/B2')/base
    if not fresh and not 'change' in j:d=Path('../iHEAR-HI3-C3-AB')/d
    if not (d/'shadow/stream.npz').exists():
        assert (d/'first_error.json').exists(),d
        return dict(run=name,group=j['group'],reason=read(d/'first_error.json')['message']),[],[],None
    with np.load(d/'shadow/stream.npz') as z:s=z['samples'];legacy=z['active']
    if inject:
        i=inject['start']
        s[i:i+inject['n'],[21,23,25]]+=inject['delta']
    ref=snapshot(read(d/'static.json')['model'])
    est=Learner(ref)
    versions=[(0,ref)]
    ns=[]
    for i,a in enumerate(s):
        t=time.perf_counter_ns()
        candidate=est.step(a[1],a[3:21],a[21:])
        if candidate is not None:
            est.live=candidate
            versions.append((i,candidate))
        ns.append(time.perf_counter_ns()-t)
    # First access to plant parameters below.
    ks=np.arange(len(s))
    true,geo=physical(d,j,ks)
    idx=np.array([x[0] for x in versions])
    bb=np.stack([x[1].beta for x in versions])
    hh=np.stack([x[1].H for x in versions])
    curve=E(bb[np.searchsorted(idx,ks,'right')-1]-true)
    basecurve=E(ref.beta-true)
    jumps=curve[idx[1:]]-E(bb[:-1]-true[idx[1:]])
    raw=E(legacy[:,5:16]-true)
    g=('offset' if name.startswith('offset') else 'pulse') if inject else j['group']
    r=dict(run=name,group=g,frames=len(s),end=(len(s)-1)*DT,whole=int(read(d/'D_RESULT.json')['status']=='COMPLETE'),
       source=digest(d/'shadow/stream.npz'),solves=est.solves,errors=est.errors,edges=len(est.stream.edges),
       updates=len(jumps),bad=int(sum(jumps>.01)),worst=max(jumps,default=0.),begin=curve[0],final=curve[-1],
       first=idx[1]*DT if len(jumps) else None,fixed=basecurve[-1],average=curve.mean(),fixed_avg=basecurve.mean(),
       legacy=raw[-1],legacy_bad=int(sum(np.diff(raw)>.01)),geo0=1000*np.linalg.norm(hh[0]-geo),
       geo1=1000*np.linalg.norm(hh[-1]-geo),min_eig=min(map(margin,bb)),
       p99_ms=np.percentile(ns,99)*1e-6,ms=sum(ns)*1e-6)
    if 'change' in j:
        t,w,*_=j['change']
        pos=np.searchsorted(idx,t/DT,'left')-1
        old=E(bb[pos]-true[-1])
        r.update(pre_final=old,after=int(sum(idx*DT>t+w)),adapt=int(old-curve[-1]>=max(.10,old*.25) and idx[-1]*DT>t+w))
    audit=[dict(run=name,**e) for e in est.events]
    for e in audit:
        if e['reason']=='offer':
            l=np.searchsorted(idx,e['i'])
            e.update(delta=jumps[l-1],effective=curve[e['i']],H=hh[l].tolist(),beta=bb[l].tolist())
    tr=[dict(run=name,s=k*DT,fixed=basecurve[k],current=curve[k],B2_shadow=raw[k]) for k in np.unique(np.r_[ks[::20],idx,ks[-1]])]
    print('%-15s %5.3f -> %5.3f # %d bad %d worst %5.3f edge%d'%(name,r['fixed'],r['final'],len(jumps),r['bad'],r['worst'],r['edges']),flush=True)
    return r,audit,tr,curve
def evaluate(label,names,fresh):
    folder=Path('versions')/label
    folder.mkdir(exist_ok=True)
    for key in ['continuous.py','reliability.py']:
        if not (folder/key).exists():shutil.copyfile(key,folder/key)
        assert digest(folder/key)==digest(key)
    with ProcessPoolExecutor(5) as pool:out=list(pool.map(assess,[(name,fresh) for name in names]))
    curves={r['run']:v for r,a,t,v in out}
    rows=[]
    for r,_,_,v in out:
        name=r['run']
        if v is not None:
            spec=next((x for x in p['inject'] if x['run']==name),None)
            j=p['jobs'].get(name)
            if j and j['push_N']:spec=dict(base=j['person'],start=round(j['start_s']/DT),n=round(j['width_s']/DT))
            if spec and spec['base'] in curves:
                clean=curves[spec['base']]
                n=min(len(clean),len(v))
                dif=v[:n]-clean[:n]
                end=spec['start']+spec['n']
                above=np.flatnonzero(dif>.01)
                r.update(pair=spec['base'],peak_excess=max(dif),tail_excess=max(dif[-101:]),
                    first_excess=above[0]*DT if len(above) else None,
                    recovery='none' if not len(above) else ('unrecovered' if above[-1]+101>=n else str(max(0,above[-1]+1-end)*DT)))
        rows.append(r)
    for key,records in [('cases',rows),('events',[e for r,a,t,v in out for e in a]),('curves',[e for r,a,t,v in out for e in t])]:
        csvsave('tables/'+label+'_'+key+'.csv',records)
if __name__=='__main__':
    label,*names=sys.argv[1:]
    full=names==['all']
    if names in (['dev'],['all']):
        names=[k for k,j in p['jobs'].items() if full or 'blind' not in j['group']]
        names.extend(x['run'] for x in p['inject'] if x['base'] in names)
    evaluate(label,names,full)
