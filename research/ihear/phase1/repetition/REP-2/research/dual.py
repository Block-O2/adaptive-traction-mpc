"""Offline only. Repeat D's independent numerical comparison with actual extended TASK packets."""
import csv, gzip, sys, json, pickle, hashlib, importlib.util
from pathlib import Path
import numpy as np
from replay import Candidate, lab, prep, guard6, kernels, readonly_body, upper, revised
from validate import equal
from task_cpp_adapter import Native

def python_only(c):
    spec=importlib.util.spec_from_file_location('spin_core','spin/kernels.py')
    m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return lab.tick42.scoped(kernels.mount(readonly_body(m),c.r.arm.__wrapped__.__globals__,
                                         tool_increment_certificate=c.tool))

def compare(tag):
    c=Candidate()
    c.execute=python_only(c)
    ext=Native(c)
    root=Path('runs')/tag
    with gzip.open(root/'inputs.pkl.gz','rb') as h:xs=pickle.load(h)
    from records import Data,P
    d=Data(tag)
    live=np.array([r['command_torque_nm'] for r in d.lists('command_receipts',P,verify=True)])
    n=len(live)-1
    assert n==d.get('core')['native']
    expected=set()
    for j,(a,h,t,b) in enumerate(d.parts):
        expected.update(range(a,b,100))
        expected.update(range(a,a+14))
        expected.update([h,t])
        if j:expected.update(range(d.parts[j-1][-1],a))
    if len(d.parts)==2:expected=set(range(n))
    actual=[x.f.k for x in xs]
    assert actual==sorted(set(actual)) and expected<=set(actual) and actual[-1]<n
    seen,inv={},{}
    rows=[]
    for x in xs:
        i=x.f.k
        assert x.f.rep==x.grid[0]
        token=list(x.sealed[0])
        for j,v in zip((0,1,4,8,9),(x.plan,x.plan.s,x.plan.lease,upper.belief,upper.cl)):
            old=token[j]
            assert seen.setdefault(old,id(v))==id(v) and inv.setdefault(id(v),old)==old
            token[j]=id(v)
        x.sealed=(tuple(token),*x.sealed[1:])
        a=c.run(x,c.original)
        b=c.run(x,ext)
        count=equal(a,b,f'{tag}.k{i}')
        assert live[i+1].tobytes()==a[-1].cmd.joint_torque_command_nm.tobytes()
        rows.append(dict(k=i,version=x.version,rep=x.f.rep,phase=x.phase.value,transition=int(x.grid[2]>=0),
                         request=x.plan.lease.request,compared=count,equal=True,
                         command_sha=hashlib.sha256(b''.join(a[-1].proof)).hexdigest()))
    assert not ext.fallback and guard6.same(c.guard)
    with open(f'tables/{tag}_dual.csv','w',newline='') as h:
        w=csv.DictWriter(h,rows[0])
        w.writeheader()
        w.writerows(rows)
    z=dict(tag=tag,task_total=n,stratified=len(rows)<n,exact_packets=len(rows),compared=sum(r['compared'] for r in rows),fallback=ext.fallback,
           live_torque_matches=len(rows),input_sha=hashlib.sha256((root/'inputs.pkl.gz').read_bytes()).hexdigest())
    Path(f'checks/{tag}_dual.json').write_text(json.dumps(z,indent=2))
    print(z)

if __name__=='__main__':
    with prep.symmetric_limit():
        for name in sys.argv[1:]:
            compare(name)
