"""Offline reader. Planner never receives a historical decision, trace or outcome."""
import json,sys
from pathlib import Path
from dataclasses import dataclass
from fractions import Fraction as F
import numpy as np
import common as arc  # Stage1J, read-only, explicitly disables native stepping
from core import Kernel,scalar
from exact_runtime_reference import certify_motion,piece_time,ExactPiece,ExactPlan
from phase_coordinates import Phase,State
from terminal_witness import wrap
from traction_mpc_stage5.full3d_adaptive_integration_v1 import rigid_table_reference as geom
from traction_mpc_stage5.task import TaskPhase
from reference_kernel import prefix
from hashlib import sha256
from functools import lru_cache
OUT=Path('data')
R=Path('../scratch')
C=.05
H=.1
V,A=arc.lim.velocity,arc.lim.acceleration
S=arc.spec
GO=np.array(S.outbound_goal_target_rad)
HOME=np.array(S.start_return_target_rad)
SPAN=GO-HOME
ROM=np.array(S.q_bounds_rad)
ROM[:,0]=np.maximum(ROM[:,0],arc.lim.rom[:,0])
ROM[:,1]=np.minimum(ROM[:,1],arc.lim.rom[:,1])
ENV=arc.sch.clearance_evaluator.envelope
keys=list(ENV.margins(GO))
g=ENV.geometry
mount=geom.STAGE5_GEOMETRY
reach=np.array([0.,ENV.shank_length_upper_m,g.cuff_distance_m+geom.SLEEVE_HALF_LENGTH_M+geom.SLEEVE_OUTER_RADIUS_M,
 g.cuff_distance_m+mount.cuff_bar_length_m/2+mount.cuff_bar_radius_m,
 g.cuff_distance_m+np.linalg.norm(mount.end_effector_from_cuff.translation)+.018])
K=g.thigh_length_m*(A[0]+V[0]**2)+reach*(sum(A)+sum(V)**2)
K[0]=0.
assert keys==['proximal_thigh_m','distal_shank_m','sleeve_m','cuff_bar_m','cuff_adapter_m']
assert ROM[0,0]>=0 and ROM[0,1]<=np.pi and g.plane_x_world[2]==0 and g.plane_z_world[2]==1
MODEL=arc.b.human_model()
FULL=Kernel(MODEL)
assert arc.matched==117 and arc.handoff['mode']=='commissioning_only'
assert arc.b.sequence==arc.handoff['belief_sequence']==351 and np.array_equal(arc.b.beta,arc.handoff['beta'])
assert np.array_equal(np.array([g.plane_x_world,g.joint_axis_world,g.plane_z_world]),np.eye(3))
assert np.array_equal(A,np.deg2rad([75,150])) and np.array_equal(V,np.deg2rad([22.5,37.5]))
FLOOR={ph:max(0.,float(np.min(arc.sch.clearance_evaluator.evaluate(np.vstack([HOME,p.goal]))))) for ph,p in arc.phases.items()}
assert arc.PARAMETERS.quadrature_order==48
SOURCES=set()
def read(p):
    SOURCES.add(p.resolve())
    return json.loads(p.read_bytes())
def save(p,obj):
    (OUT/p).write_text(json.dumps(obj,ensure_ascii=False,indent=1,allow_nan=False,
        default=lambda z:z.tolist() if isinstance(z,np.ndarray) else z.item()))
def sha(p):return sha256(Path(p).read_bytes()).hexdigest()
@dataclass
class Input:
    id:str
    group:str
    phase:str
    epoch:float
    ph:object
    st:object
    target:np.ndarray
    obs:np.ndarray
    w:np.ndarray
    override:object=None
    held:object=None
    elapsed:float=0.
    source:float=None
    proof:object=None
    @property
    def sign(self):return self.ph.sign
    @property
    def goal(self):return abs(self.target-self.ph.start)
    @property
    def offset(self):return self.obs[0]-self.ph.physical(self.st)[0]
    @property
    def floor(self):return FLOOR[self.phase] if self.group=='D' else 0.
    def residual(self):
        if self.override is not None:return self.override.copy()
        return self.w-FULL.calc('Full',*(self.obs[:,None,:]))[0]
    def row(self):
        return dict(id=self.id,group=self.group,phase=self.phase,epoch=self.epoch,
            start=self.ph.start,original=self.ph.goal,target=self.target,jet=[self.st.p,self.st.v,self.st.a],
            obs=self.obs,w=self.w,res=self.residual(),elapsed=self.elapsed,source=self.source,
            held=None if self.held is None else self.held.digest,floor=self.floor)
def agrees(s,x):
    p=s.plan.sample(0.)
    return max(abs(np.array([p.p,p.v,p.a])-np.array([x.st.p,x.st.v,x.st.a])).ravel())<=1e-10
def motion_proof(s):
    # Invariant of an already held immutable polynomial with the SAME hard limits.
    cert=certify_motion(s,arc.sch,arc.b)
    assert cert['accepted']
    return (s.digest,V.tobytes(),A.tobytes(),ROM.tobytes())
@lru_cache(None)
def inputs():
    frozen=read(arc.src/'D_RESULT.json')
    assert frozen['model_updates_TASK']==frozen['identifier_residual_updates_TASK']==0
    hist=[];known={};prev=None
    for i,z in arc.snapshots.items():
        d=z['d'];t=arc.trace[z['idx']];phase=d['phase'];ph=z['ph']
        target=GO if phase=='OUTBOUND' else np.deg2rad([5.5,10.])
        assert abs(t['time_s']-d['time_s'])<1e-8
        assert phase==t['phase'] or (t['phase']=='HOLD' and phase=='RETURN' and t['time_s']==arc.entry['time_s'])
        assert d['certificate']['feasible'] and d['certificate']['geometry']['threshold_m']==FLOOR[phase]
        assert d['normal_plan_applied'] and not d['residual_measurement']['identifier_update']
        if phase=='RETURN' and 'endpoint_rad' in d['terminal_endpoint_family']:
            assert np.array_equal(target,d['terminal_endpoint_family']['endpoint_rad'])
        obs=np.array([t['estimated_state'][:2],t['estimated_state'][2:],t['observed_acceleration_rad_s2']])
        x=Input(str(i),'D',phase,d['time_s'],ph,z['st'],target,obs,np.array(t['measured_force_n']+t['measured_moment_nm']))
        assert np.max(abs(x.residual()-d['residual']))<1e-9
        assert np.max(abs(np.array(ph.physical(z['st']))-[t[k] for k in ('reference_q_rad','reference_dq_rad_s','reference_ddq_rad_s2')]))<=1e-10
        if z['inc'] is not None:
            x.held=prev['s'];x.elapsed=float(F((z['idx']-prev['idx'])*20)*F(.00025))
            x.source=origin
            x.proof=proof
            assert agrees(z['inc'],x)
        if z['inc'] is None or d['selected'] or d.get('feasible_seed_repair'):origin=x.epoch
        proof=motion_proof(z['s'])
        hist.append(x); known[x.id]=z;prev=z
    stress=[]
    def challenge(label,group,row):
        phase=row['phase'];q,v,a=np.array(row['reference'])
        ph=Phase(HOME,GO) if phase=='OUTBOUND' else Phase(GO,HOME)
        st=State(ph.sign*(q-ph.start),ph.sign*v,ph.sign*a)
        assert np.array_equal(row['goal'],ph.goal) and row['model']==351
        assert np.array_equal(row['velocity'],V) and np.array_equal(row['acceleration'],A)
        x=Input(label,group,phase,row['epoch'],ph,st,ph.goal,np.array(row['observed']),np.array(row['wrench']),
            np.array(row['residual']) if group=='R1.2' else None)
        assert np.max(abs(x.residual()-row['residual']))<1e-9
        stress.append(x)
    p=R/'engineering_repair_r1_2/evidence'
    b=read(p/'frozen_belief.json')['historical_belief']
    assert np.array_equal(b['beta'],arc.b.beta)
    for key,rows in read(p/'terminal_cases.json')['C3'].items():challenge('R12_'+key,'R1.2',rows[0])
    for ver in ['n','n1','n2','n3']:
        folder='nominal_'+('c3' if ver=='n' else ver)
        rows=read(R/('engineering_repair_r2_'+ver)/'evidence/runs'/folder/'plans.json')
        challenge(ver,'R2',rows[-1])
    return hist,stress,known
if __name__=='__main__':
    hist,stress,known=inputs()
    print(len(hist),len(stress),K,FLOOR,keys)
    save('inputs.json',[x.row() for x in hist+stress])
    print([(x.id,x.phase,x.epoch-arc.handoff['epoch']) for x in stress])
    print('matched targets',sum(np.array_equal(known[x.id]['s'].candidate.q_waypoint_rad,x.target) for x in hist))
