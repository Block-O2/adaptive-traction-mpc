"""Paired local policy replays with the frozen residuals and exact applied forks."""
from pathlib import Path
from dataclasses import replace
import importlib.util
import json,pickle,sys
import numpy as np

root=Path(__file__).resolve().parent
sys.path[:0]=[str(root/'runtime/controller'),str(root/'runtime')]
import baseline,side_native
side_native.install()
import fast42
fast42.install()
from physical_candidate import PhysicalPolicy, gap_bounds
from frozen_commissioning import INPUTS,INPUT_SHA
from hashlib import sha256
from normal_reference import fork_values
from period44 import H,DT

frozen=root.with_name('engineering_repair_r2_n')
oldfile=frozen/'runtime/controller/physical_candidate.py'
spec=importlib.util.spec_from_file_location('archived_r2n_physical',oldfile)
old=importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)
raw=INPUTS.read_bytes()
assert sha256(raw).hexdigest()==INPUT_SHA
initial=pickle.loads(pickle.loads(raw)[0])
archive=json.loads((root.with_name('engineering_repair_r1_2')/'evidence/terminal_cases.json').read_bytes())
all_cases={}
for name in ('original','out_hip_held','out_knee_held'):
    inputs=archive['C3'][name]
    first=inputs[0]
    q,v,a=np.asarray(first['reference'])
    x=replace(initial['x'],q_rad=q,dq_rad_s=v,ddq_rad_s2=a)
    actual=[]
    for row in inputs:
        np.testing.assert_array_equal([x.q_rad,x.dq_rad_s,x.ddq_rad_s2],row['reference'])
        k=dict(initial,x=x,observed=np.array(row['observed']),wrench=np.array(row['wrench']),
               offset=np.array(row['offset']),residual=np.array(row['residual']),source=row['source'],
               task_elapsed=row['task_elapsed'],epoch_s=row['epoch'])
        before,r0=old.PhysicalPolicy('C3')(**k)
        after,r1=PhysicalPolicy('C3')(**k)
        assert before.normal.digest==after.normal.digest
        for field in ('selected','cost','pred','ra','rj','progress','held','normal_rest'):
            assert r0[field]==r1[field] and r1[field]==row[field],field
        # Across both ticks the largest loss of shank height is bounded for
        # all continuous current actions and continuations, independent of J.
        env=k['scheduler'].clearance_evaluator.envelope
        V=k['limits'].velocity
        L=env.geometry.thigh_length_m
        S=env.shank_length_upper_m
        R=np.hypot(env.geometry.plane_x_world[2],env.geometry.plane_z_world[2])
        floor=gap_bounds(env,x.q_rad[None,:],V,k['limits'].acceleration,DT)['distal_shank_m']
        floor-=2*H*R*((L+S)*V[0]+S*V[1])
        assert floor>0 and r1['next_geometry']['method']=='all_actions_clear'
        end=after.normal.sample(H)
        if name!='original':
            axis=0 if name=='out_hip_held' else 1
            assert r1['held'][axis] and r1['selected'][axis]==0 and end.q_rad[axis]==q[axis]
        actual.append(dict(action=r1['selected'],cost=r1['cost'],held=r1['held'],rest=r1['normal_rest'],
            digest=after.normal.digest,end=[[str(y) for y in col] for col in fork_values(end)],
            two_ticks_all_actions_shank_lower_m=floor,lookahead=r1['next_geometry']))
        x=end
    assert actual[-1]['rest']
    all_cases[name]=actual
(root/'evidence/regression_terminal.json').write_text(json.dumps(all_cases,indent=1,allow_nan=False))
print('Endpoint and independent-axis identical applied forks',[(k,len(v)) for k,v in all_cases.items()])

