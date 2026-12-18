"""Compare entire frozen far-field candidate pools and exact endpoint handoffs."""
import importlib.util
import json,pickle,sys
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import numpy as np

root=Path(__file__).resolve().parent
sys.path[:0]=[str(root/'runtime/controller'),str(root/'runtime')]
import baseline,side_native
side_native.install()
import fast42
fast42.install()
from physical_candidate import PhysicalPolicy
from light_packet import Denied
from frozen_commissioning import INPUTS,INPUT_SHA
from normal_reference import fork_values

def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    obj=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj

before=root.with_name('engineering_repair_r2_n2')
src=before/'runtime/controller'
saved=sys.modules['local_shank']
sys.modules['local_shank']=module('frozen_shank',src/'local_shank.py')
try:
    old=module('frozen_candidate',src/'physical_candidate.py').PhysicalPolicy
finally:
    sys.modules['local_shank']=saved

def exhaust(cls,k):
    accepted=[]
    class Collect(cls):
        def admit(self,*args):
            p,_=super().admit(*args)
            accepted.append(p.normal.digest)
            raise Denied('OFFLINE_CONTINUE_THROUGH_POOL')
    observer=Collect('C3')
    observer.audit=True
    try:
        observer(**k)
    except Denied:
        pass
    return accepted, observer.record[-1]

raw=INPUTS.read_bytes()
assert sha256(raw).hexdigest()==INPUT_SHA
initial=pickle.loads(pickle.loads(raw)[0])
archive=json.loads((root.with_name('engineering_repair_r1_2')/'evidence/terminal_cases.json').read_bytes())
result={}
for name in ('original','out_hip_held','out_knee_held'):
    rows=archive['C3'][name]
    q,v,a=np.asarray(rows[0]['reference'])
    x=replace(initial['x'],q_rad=q,dq_rad_s=v,ddq_rad_s2=a)
    chain=[]
    for row in rows:
        np.testing.assert_array_equal([x.q_rad,x.dq_rad_s,x.ddq_rad_s2],row['reference'])
        k=dict(initial,x=x,observed=np.array(row['observed']),wrench=np.array(row['wrench']),
               offset=np.array(row['offset']),residual=np.array(row['residual']),source=row['source'],
               task_elapsed=row['task_elapsed'],epoch_s=row['epoch'])
        original,r0=old('C3')(**k)
        new,r1=PhysicalPolicy('C3')(**k)
        assert original.normal.digest==new.normal.digest
        for field in ('cost','pred','ra','rj','progress','selected','held','normal_rest','lo','hi'):
            assert r0[field]==r1[field]==row[field],field
        pool0,a0=exhaust(old,k)
        pool1,a1=exhaust(PhysicalPolicy,k)
        assert pool0==pool1 and len(pool1)>0
        assert a0['components']==a1['components'] and a0['candidates']==a1['candidates']
        end=new.normal.sample(.05)
        if name!='original':
            axis=int(name=='out_knee_held')
            assert r1['held'][axis] and end.q_rad[axis]==q[axis] and r1['selected'][axis]==0
        chain.append(dict(domain=[r1['lo'],r1['hi']],pool=a1['candidates'],accepted=pool1,
            objective_equal=True,cost=r1['cost'],terms=[r1[n] for n in ('pred','ra','rj','progress')],
            action=r1['selected'],rest=r1['normal_rest'],exact_end=[[str(y) for y in r] for r in fork_values(end)]))
        x=end
    assert chain[-1]['rest']
    result[name]=chain
(root/'evidence/gate_b.json').write_text(json.dumps(result,indent=1))
print('PASS endpoint / hip held / knee held',[(k,len(v)) for k,v in result.items()])

