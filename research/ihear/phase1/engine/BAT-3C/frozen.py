"""Bounded, in-memory module measurements. No launchers, control loop, or writer."""
from pathlib import Path
from types import SimpleNamespace
from fractions import Fraction as F
from dataclasses import replace
import os,sys,time,resource,random,hashlib,json,gzip,pickle,ast,gc,cProfile,csv
import numpy as np
R=Path.cwd().parent
O=Path('bench');O.mkdir(exist_ok=True)
assert os.sched_getaffinity(0)=={2} and not os.getenv('P44_ID_ON')
r=R/'scratch/engineering_repair_r2_n3/runtime'
b=R/'BAT-1/evidence/runs/B'
def read(k):return json.loads((b/(k+'.json')).read_bytes())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
ver=json.loads((b.parents[1]/'versions_B.json').read_bytes())
assert all(sha(k)==v for k,v in ver['sha256'].items() if not k.endswith('/BAT-1/run.sh'))
fixture=r/'controller/source/fixtures.py'
assert fixture.read_bytes()==(Path(__import__('os').environ['IHEAR_ROOT'])/'core/research/local_studies/ihear_lab_stage1e_v1/fixtures.py').read_bytes()
sys.path[:0]=list(map(str,[Path.cwd(),r/'controller',r]))
import baseline
from baseline import rt
import optimize,side_native,fast42
optimize.install();side_native.install(False);fast42.install()
import exact_cache,original_exact_sampler
exact_cache.install();original_exact_sampler.install()
from cases import INTERFACE,MAIN
from frozen_commissioning import INPUTS,INPUT_SHA
from traction_mpc_stage5.fresh_qualification_v1.scenario import hidden_plant
from traction_mpc_stage5.full3d_adaptive_integration_v1.execution_policy import ScientificPlanLifecycle,SimulationVersion
from traction_mpc_stage5.full3d_adaptive_integration_v1.online_planning import PlanRequest
from traction_mpc_stage5.full3d_adaptive_integration_v1.fast_physics_monitor import FastTruePhysicsMonitor
from time_adapter import from_scheduler
from native_integration import model_key
from phase_coordinates import Phase,Limits,State
from normal_reference import normal_schedule,fork_values
from terminal_witness import wrap
from exact_runtime_reference import ExactPiece,ExactPlan,certify_motion
from bridge import load_math
from profiling import meter
import fast_native
assert sha(fast_native.__file__)==ver['sha256'][str(Path(fast_native.__file__).resolve())]
case=INTERFACE['cases'][0];casefile=MAIN/case['path']
assert sha(casefile)==case['sha256']==read('setup')['casehash']
human,geometry,spec,_=hidden_plant(case['case'])
assert sha(INPUTS)==INPUT_SHA==read('identifier_off')['input_sha256']
belief=pickle.loads(pickle.loads(INPUTS.read_bytes())[0])['belief']
assert belief.sequence==351 and np.array_equal(belief.beta,read('D_HANDOFF')['beta'])
mo=belief.human_model();opts=baseline.params()['autonomous_recovery_options']
cl=rt.CombinedRigidTableClearanceV1(rt.SessionClearanceContract(mo.geometry,geometry_source='ONLINE_EFFECTIVE_HIP_AND_THIGH_PLUS_STRUCTURAL_PRIOR_SHANK_LENGTH_SET'),rt.RigidTableReferenceEnvelopeV1(mo.geometry),use_monotonic_certificate=bool(opts.get('monotonic_clearance_certificate',False)))
sch=from_scheduler(rt.QuinticHumanWaypointSchedulerV1(spec,mo,reference_period_s=rt.CONTROL_DT_S,clearance_evaluator=cl,clearance_source='DEV_D_CAUSAL_EFFECTIVE_RIGID_TABLE_ENVELOPE',preserve_task_endpoint_clearance_floor=True,require_continuous_nonpenetrating_path=True,use_duration_lower_bound=bool(opts.get('duration_lower_bound',False)),reference_velocity_fraction=opts.get('reference_velocity_fraction',.6) if opts.get('reference_pacing') else 1.,reference_acceleration_fraction=opts.get('reference_acceleration_fraction',.5) if opts.get('reference_pacing') else 1.))
assert model_key(belief,cl)==ast.literal_eval(read('identity')['key']),model_key(belief,cl)
lim=Limits(np.asarray(spec.task_joint_velocity_limit_rad_s)*sch.reference_velocity_fraction,np.asarray(spec.task_joint_acceleration_limit_rad_s2)*sch.reference_acceleration_fraction,np.c_[mo.q_min_rad,mo.q_max_rad])
world,L=load_math(lim,spec,sch,belief,Phase(np.array(spec.start_return_target_rad),spec.outbound_goal_target_rad))
alloc=rt.default_engineering_cuff_allocator()
contract=rt.HumanWaypointMPCShadowContractV1(spec,mo,alloc)
print('frozen model and environment OK')
records=read('native_metrics')['requests'];w=read('receipts')[1:];tr=read('D_TRACE')
ds=read('D_DECISIONS');plans=read('planning')
schedules={int(t['id']):t for t in map(json.loads,gzip.open(b/'schedules.jsonl.gz'))}
def restore(idx):
 a=schedules[idx];ph=Phase(np.array(a['start']),np.array(a['goal']))
 pieces=tuple(ExactPiece(float(F(p['T'])),tuple(tuple(map(F,c)) for c in p['coef']),F(p['T'])) for p in a['pieces'])
 d=plans[idx]
 if d['selected']=='inc':
  s=restore(idx-1).suffix(d['input']['elapsed'])
 else:
  prefix=world.prefix(State(*np.array(d['input']['jet'])),np.array([d['choice']['u0'],d['choice']['u1']]),world.H)
  s=wrap(ExactPlan((prefix,*pieces[1:])),ph,rt.TaskPhase(a['phase']),Phase(ph.start,np.array(a['target'])))
 assert all(p.coefficients==q.coefficients for p,q in zip(s.plan.pieces,pieces))
 assert s.digest==a['digest']==plans[idx]['digest'],idx
 return s
def ledger(n):
 life=ScientificPlanLifecycle(None,version_provider=None)
 for row in records[:n]:
  i=row['request_id']
  life._requests.append(PlanRequest(**{k:row[k] for k in PlanRequest.__annotations__}))
  for k in ('source','receipt','activation'):
   if k+'_simulation_version' in row:getattr(life,k+'_versions')[i]=SimulationVersion(**row[k+'_simulation_version'])
  life._events.append({k:v for k,v in row.items() if k not in PlanRequest.__annotations__ and not k.endswith(('_ms','_version')) and k not in ['execution_mode','host_delay_injection_s','conservative_activation_ns']})
 assert life.records()==records[:n]
 return life
def jet(x):return np.array([x.q_rad,x.dq_rad_s,x.ddq_rad_s2])
