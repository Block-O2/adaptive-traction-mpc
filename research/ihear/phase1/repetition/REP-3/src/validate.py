"""Fail at first field mismatch, including dtype, shape and zero sign."""
import sys, os, json, csv, hashlib, pickle
from pathlib import Path
from collections import Counter
import numpy as np
from replay import data, Candidate, prep, guard6
from dataclasses import is_dataclass, fields

def equal(a,b,path=''):
    if isinstance(a,np.ndarray):
        if type(b)!=type(a) or a.dtype!=b.dtype or a.shape!=b.shape or a.tobytes()!=b.tobytes():
            raise AssertionError((path,repr(a),repr(b),a.tobytes().hex(),b.tobytes().hex()))
        return a.size
    if isinstance(a,dict):
        assert isinstance(b,dict) and a.keys()==b.keys(),(path,a.keys()^b.keys())
        return sum(equal(a[k],b[k],path+'.'+k) for k in a)
    if isinstance(a,(list,tuple)):
        assert type(a)==type(b) and len(a)==len(b),(path,len(a),len(b))
        return sum(equal(i,j,path+'.'+str(k)) for k,(i,j) in enumerate(zip(a,b)))
    if is_dataclass(a) or hasattr(a,'__dict__'):
        assert type(a)==type(b),(path,type(a),type(b))
        if hasattr(a,'__dict__'):return equal(vars(a),vars(b),path)
        return sum(equal(getattr(a,k.name),getattr(b,k.name),path+'.'+k.name) for k in fields(a))
    if isinstance(a,(float,np.floating)):
        assert np.asarray(a).dtype==np.asarray(b).dtype and np.asarray(a).tobytes()==np.asarray(b).tobytes(),(path,a,b)
    elif isinstance(a,(bool,np.bool_)):
        assert isinstance(b,(bool,np.bool_)) and bool(a)==bool(b),(path,a,b)
    else:assert type(a)==type(b) and a==b,(path,a,b)
    return 1

def digest(x):return hashlib.sha256(pickle.dumps(x,5)).hexdigest()
def check(only):
    c=Candidate()
    xs=data()
    ys=data('gold')
    before=digest(xs)
    arms=[('A',c.original)]
    if only!='A':
        from task_cpp_adapter import Native
        ext=Native(c)
        arms=[('B',ext)] if only=='B' else arms+[('B',ext)]
    records=[]
    for name,arm in arms:
        counts=Counter()
        for i,(x,y) in enumerate(zip(xs,ys)):
            token= c.run(x,arm)
            assert (x.f.k,x.parent)==(i,2048+i)
            assert token[:-1]==(x.step,x.parent,x.phase.value,x.version,x.plan.lease.request,x.plan.s.digest,y.j.tobytes())
            count=equal(y,token[-1],f'{name}.{i}')
            counts[x.phase.value]+=1
            if name==arms[-1][0]:
                records.append(dict(k=i,global_i=i+2048,phase=x.phase.value,lease_phase=x.plan.phase.value,
                    request=x.plan.lease.request,begin=x.plan.begin,source=x.plan.source,kind=x.plan.kind,
                    entry=int(i==x.plan.begin),changed=int(i>0 and xs[i-1].phase!=x.phase),mismatch=int(x.phase!=x.plan.phase),
                    parent=x.parent,history=x.response[-1]['receipt_index'],held=int(y.motion['held']),filter=y.status,
                    mode=y.mode,inc=int(y.inc['active']),clearance=int(y.clearance['active']),elements=count,
                    min_gap=min(min(s.bound) for s in y.pred[:2]),proof=hashlib.sha256(b''.join(y.proof)).hexdigest(),
                    exact=1))
        print(name,counts,c.r.robot_same,c.r.robot_miss,guard6.same(c.guard))
        assert digest(xs)==before and guard6.same(c.guard)
    if only:return
    assert c.r.robot_same==len(xs) and c.r.robot_miss==0 and ext.fallback==0
    assert sum(r['entry'] for r in records)==240
    assert [r['k'] for r in records if r['changed']]==[1137,1238]
    dest=Path(os.environ.get('B44_RESULT','.'))
    with (dest/'tables/ticks.csv').open('w',newline='') as h:
        w=csv.DictWriter(h,records[0]);w.writeheader();w.writerows(records)
    details=dict(passed=len(records),source_unchanged=True,arms=['A','B'],fallback=ext.fallback,
         full_comparisons_per_arm=sum(r['elements'] for r in records),motion_hold=sum(r['held'] for r in records),
         intervention=sum(r['inc']+r['clearance'] for r in records),phase_overlap=sum(r['mismatch'] for r in records),
         transition=[r['k'] for r in records if r['changed']],phases=counts)
    (dest/'results/parity.json').write_text(json.dumps(details,indent=2))
    print(details)

if __name__=='__main__':
    with prep.symmetric_limit():check(sys.argv[1] if len(sys.argv)>1 else '')
