"""Replay only the three requested archived normal decision states."""
from pathlib import Path
from fractions import Fraction
from dataclasses import replace
import json
import pickle
import sys
import numpy as np

root = Path(__file__).resolve().parent
sys.path[:0] = [str(root/'runtime/controller'), str(root/'runtime')]
import baseline
import side_native
side_native.install()
import fast42
fast42.install()
from physical_candidate import PhysicalPolicy
from normal_reference import ForkSample
from light_packet import Denied
from frozen_commissioning import INPUTS, INPUT_SHA
from hashlib import sha256
from traction_mpc_stage5.task import TaskPhase
from cases import registered
from traction_mpc_stage5.fresh_qualification_v1.scenario import hidden_plant
from traction_mpc_stage5.cr12_plant import build_stage5_cr12_model_xml
import mujoco

read = lambda p: json.loads(p.read_bytes())
r12 = root.with_name('engineering_repair_r1_2')/'evidence'
r1 = root.with_name('engineering_repair_r1')/'evidence/scientific/measurements/sci_r1_frozen_c3/inputs.pkl'
blob = INPUTS.read_bytes()
assert sha256(blob).hexdigest() == INPUT_SHA
states = pickle.loads(blob)
base = next(k for item in states if (k:=pickle.loads(item))['task_phase'] is TaskPhase.RETURN)
cases = [('R1_350', 'C3', pickle.loads(pickle.loads(r1.read_bytes())[7]), True)]
assert abs(cases[0][2]['task_elapsed']-.350)<1e-10
records = {}
terminal = read(r12/'terminal_cases.json')
extended = read(r12/'extended_r12.json')
for name, arm, row, prior, expected in [
        ('illegal_return_C2','C2',terminal['C2']['return_hip_held'][0],None,False),
        ('illegal_return_C3','C3',terminal['C3']['return_hip_held'][0],None,False),
        ('negative_s_return','C2',extended['C2']['return_negative'][5],extended['C2']['return_negative'][4],True)]:
    q,v,a = np.asarray(row['reference'])
    x = replace(base['x'],q_rad=q,dq_rad_s=v,ddq_rad_s2=a) if prior is None else ForkSample(
        q,v,a, tuple(tuple(map(Fraction,axis)) for axis in prior['exact_end']))
    k = dict(base,x=x,observed=np.array(row['observed']),wrench=np.array(row['wrench']),
             residual=np.array(row['residual']),source=row['source'],epoch_s=row['epoch'],
             task_elapsed=row['task_elapsed'],offset=np.array(row['offset']))
    np.testing.assert_array_equal(k['phase'].goal,row['goal'])
    cases.append((name,arm,k,expected))
for name,arm,k,expected in cases:
    policy = PhysicalPolicy(arm)
    try:
        p,row = policy(**k)
    except Denied:
        p,row = None,policy.record[-1]
    assert (p is not None) == expected
    if not expected:
        assert any('distal_shank' in x['reason'] for x in row['rejected'])
    records[name] = dict(row, accepted=p is not None,
                         packet_fields=list(vars(p)) if p else [])
human, geom, *_ = hidden_plant(registered()[0]['case'])
m = mujoco.MjModel.from_xml_string(build_stage5_cr12_model_xml(human, geometry=geom))
d = mujoco.MjData(m)
d.qpos[[m.joint(n).qposadr[0] for n in ('hip_joint','knee_joint')]]=cases[1][2]['x'].q_rad
mujoco.mj_kinematics(m,d)
physical={}
for part in ('shank_geom','sleeve_geom'):
    i=m.geom(part).id
    u=abs(d.geom_xmat[i,8])
    r,h=m.geom_size[i,:2]
    cap=m.geom_type[i]==mujoco.mjtGeom.mjGEOM_CAPSULE
    physical[part]=d.geom_xpos[i,2]-d.geom_xpos[m.geom('bed').id,2]-h*u-r*(1 if cap else np.sqrt(max(0,1-u*u)))
assert max(physical.values())<0
records['illegal_static_physical_m']=physical
(root/'evidence/regressions.json').write_text(json.dumps(records,default=baseline.rt._jsonable,indent=1,allow_nan=False))
print({name:r.get('accepted') for name,r in records.items()})

