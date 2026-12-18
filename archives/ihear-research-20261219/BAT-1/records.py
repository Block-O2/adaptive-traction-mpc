"""Independent post-processing. No imports from the control process."""
import json, gzip, os
from pathlib import Path
from fractions import Fraction
import numpy as np
BASE=Path(os.environ.get('P43_DATA','evidence'))
DT=.00025
def read(p):return json.loads(p.read_bytes())
def write(p,v):
    p.write_text(json.dumps(v,ensure_ascii=False,indent=1,allow_nan=False,
        default=lambda z:z.tolist() if isinstance(z,np.ndarray) else z.item()))
def get(p,key):return read(p/(key+'.json'))
def rows(p,key):
    with gzip.open(p/(key+'.jsonl.gz'),'rt') as f:
        for line in f:yield json.loads(line)
def analytic(s,t):
    # Different implementation from the online exact sampler. Work in local
    # normalized time. Only the constant endpoint is used after the last piece.
    start=np.array(s['start'])
    sign=np.sign(np.subtract(s['goal'],start))
    t=np.array(t)
    z=np.zeros((len(t),4,2))
    left=0.
    for j,p in enumerate(s['pieces']):
        dur=float(Fraction(p['T']))
        right=left+dur
        use=(t>=left)&(t<right)&(t<s['duration'])
        u=(t[use]-left)/dur
        for ax,c in enumerate(p['coef']):
            co=np.array([float(Fraction(v)) for v in c])
            for d in range(4):
                z[use,d,ax]=np.polynomial.polynomial.polyval(u,co)
                co=np.polynomial.polynomial.polyder(co)/dur
        left=right
    z*=sign
    z[:,0]+=start
    z[t>=s['duration'],0]=s['target']
    return z
def actual(p):return np.load(p/'physical.npz')['samples']
def reference(p,n):
    # Reconstruct from original plans (not from reissued suffixes).
    rr=list(rows(p,'schedules'))
    plans=get(p,'planning')
    new=[(d,s) for d,s in zip(plans,rr) if d['selected']=='new' and d['normal_plan_applied']]
    a=get(p,'identity')['start_step']
    starts=[d['first_step']-a for d,s in new]
    z=np.full((n,4,2),np.nan)
    for (d,s),start,stop in zip(new,starts,starts[1:]+[n]):
        z[start:stop]=analytic(s,np.arange(stop-start)*DT)
    return z
def splits(p,n):
    start=get(p,'D_HANDOFF')['epoch']
    cuts=[(0,'OUTBOUND')]+[(round((e['time_s']-start)/DT),e['new']) for e in get(p,'D_EVENTS') if e['event']=='PHASE_CHANGE']
    return {**{phase:(i,j) for (i,phase),j in zip(cuts,[c[0] for c in cuts[1:]]+[n-1])},'TASK':(0,n-1)}
def goal(phase):
    return np.deg2rad([5.,10.] if phase=='RETURN' else [120.,120.])
def arrived(qv,phase):
    return (np.max(abs(qv[...,:2]-goal(phase)),axis=-1)<=np.deg2rad(1)) & (np.max(abs(qv[...,2:4]),axis=-1)<=np.deg2rad(2))
