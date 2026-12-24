"""Read-only boundary adapter. No run loop, plant integration, ctrl or apply call."""
import os,sys,json,inspect,gzip,copy,importlib,hashlib,ast,time
from dataclasses import replace,dataclass
from pathlib import Path
from types import SimpleNamespace as NS
import numpy as np
import mujoco
C=Path('../BAT-3C')
D=Path('../BAT-3C.2')
E=Path('../BAT-3C.3')
A=D/'evidence/D5b/runs/B'
sys.path.append(str(C.resolve()))
assert os.environ['P44_ID_ON']=='1' and os.environ['P5_ARM']=='C3'
from types import SimpleNamespace
import pickle
R=Path.cwd().parent
r=R/'scratch/engineering_repair_r2_n3/runtime'
b=R/'BAT-1/evidence/runs/B'
def read(k):return json.loads((b/(k+'.json')).read_bytes())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
ver=json.loads((b.parents[1]/'versions_B.json').read_bytes())
ver['sha256']={str(Path(os.environ['IHEAR_ROOT'])/k):v for k,v in ver['sha256'].items()}
ver['sha256'].update({str(Path(os.environ['IHEAR_ROOT'])/k):v for k,v in json.loads(Path('work/native.json').read_bytes()).items()})
assert all(sha(k)==v for k,v in ver['sha256'].items() if not k.endswith('/BAT-1/run.sh'))
fixture=r/'controller/source/fixtures.py'
assert fixture.read_bytes()==(Path(__import__('os').environ['IHEAR_ROOT'])/'core/research/local_studies/ihear_lab_stage1e_v1/fixtures.py').read_bytes()
sys.path[:0]=list(map(str,[Path.cwd()/'providers',r/'controller',r]))
import baseline
from baseline import rt
import optimize,side_native,fast42
optimize.install();side_native.install(False);fast42.install()
import exact_cache,original_exact_sampler
exact_cache.install();original_exact_sampler.install()
from cases import INTERFACE,MAIN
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
assert sha(casefile)==case['sha256']
_,_,spec,_=hidden_plant(case['case'])
human,geometry=rt.high_rom_deployable_prior(),rt.STAGE5_GEOMETRY

def build(belief):
    mo=belief.human_model();opts=baseline.params()['autonomous_recovery_options']
    cl=rt.CombinedRigidTableClearanceV1(rt.SessionClearanceContract(mo.geometry,geometry_source='ONLINE_EFFECTIVE_HIP_AND_THIGH_PLUS_STRUCTURAL_PRIOR_SHANK_LENGTH_SET'),rt.RigidTableReferenceEnvelopeV1(mo.geometry),use_monotonic_certificate=bool(opts.get('monotonic_clearance_certificate',False)))
    sch=from_scheduler(rt.QuinticHumanWaypointSchedulerV1(spec,mo,reference_period_s=rt.CONTROL_DT_S,clearance_evaluator=cl,clearance_source='DEV_D_CAUSAL_EFFECTIVE_RIGID_TABLE_ENVELOPE',preserve_task_endpoint_clearance_floor=True,require_continuous_nonpenetrating_path=True,use_duration_lower_bound=bool(opts.get('duration_lower_bound',False)),reference_velocity_fraction=opts.get('reference_velocity_fraction',.6) if opts.get('reference_pacing') else 1.,reference_acceleration_fraction=opts.get('reference_acceleration_fraction',.5) if opts.get('reference_pacing') else 1.))
    lim=Limits(np.asarray(spec.task_joint_velocity_limit_rad_s)*sch.reference_velocity_fraction,np.asarray(spec.task_joint_acceleration_limit_rad_s2)*sch.reference_acceleration_fraction,np.c_[mo.q_min_rad,mo.q_max_rad])
    world,L=load_math(lim,spec,sch,belief,Phase(np.array(spec.start_return_target_rad),spec.outbound_goal_target_rad))
    alloc=rt.default_engineering_cuff_allocator()
    contract=rt.HumanWaypointMPCShadowContractV1(spec,mo,alloc)
    return dict(belief=belief,mo=mo,cl=cl,sch=sch,world=world,L=L,lim=lim,contract=contract,alloc=alloc,opts=opts)
globals().update(build(rt.StateResidualBeliefUpdaterV22(rt.nominal_control_geometry(),rom_human=human).snapshot()))
import channel,bridge
from bridge import jet,clean
from native_integration import model_key
from traction_mpc_stage5.full3d_adaptive_integration_v1.fast_plant import CachedStage5CR12SensorBoundaryPlant
from traction_mpc_stage5.loaded_supervisor import Stage5LoadedTrackBrakeSupervisor
from traction_mpc_stage5.controller_interface import InterfaceAwareHumanStateObserver
from traction_mpc_stage5.full3d_adaptive_integration_v1.command_response_history import CommandResponseHistory
from traction_mpc_stage4.measurement import ControllerMeasurement
import tick42
import base
from base import snapshot,revive,get,save,load,clock
from timers import mark,span,put
import predict as pred
np.cross=pred.accel.base_cross
assert Path(bridge.__file__).resolve()==Path('providers/bridge.py').resolve()
key=model_key(belief,cl)
def bat():
 b=bridge.BAT.__new__(bridge.BAT)
 b.w,b.lib,b.mode,b.rows,b.pools,b.active,b.proof,b.sch,b.b,b.eta=world,L,'B',[],[],None,None,sch,belief,None
 return b
# Exact D5 computation through final filter, target check and pre-transport point.
code=(D/'results/instrumented_execution.txt').read_text().split('    command, command_result, decision, mapped, observation, interface, measurement, candidate, filter_unchanged, torque_unsaturated, actual_target_check, clearance_feedback_record, acceleration_request_record = _transport')[0]
assert code.rstrip()==(C/'versions/execute.txt').read_text().split('    def commit(receipt):')[0].rstrip()
ns=dict(rt._execute_interval.__globals__)
exec(compile('from __future__ import annotations\n'+code+'    return command, decision.mode, command_result.filter_result.status, filter_unchanged, torque_unsaturated, actual_target_check\n','<frozen D5 without commit>', 'exec'),ns)
compute=tick42.scoped(ns['_execute_interval'])
N=2387
H=5_000_000
step=lambda k:40200+20*k
q0={'autonomous_recovery_options':opts}
def sensor_plant():
 p=CachedStage5CR12SensorBoundaryPlant(human,geometry=geometry)
 p.translational_velocity_feedback_source='robot_joint_cuff_jacobian'
 return p
@dataclass
class Frame:
 k:int
 obs:object
 it:object
 meas:object
 fast:object
 slow:object
 capture:int
 @property
 def t(self):return self.meas.sample_time_s
 def current(self):
  return pred.State(*np.split(self.obs.as_array(),2),self.fast,np.r_[self.it.measured_force_world_n,self.it.measured_moment_world_nm],self.it.human_position_world_m)
def sensing():
 # Offline materialisation only. Pass only projected measurements to the experiments.
 p=sensor_plant()
 observer=InterfaceAwareHumanStateObserver()
 observer._last=revive(q0['observer']['_last'])
 m0=revive(q0['measurement_layer']['_current'])
 X=np.load(E/'raw/input.npy')
 with gzip.open(A/'native/runtime_artifacts.json.gz') as g:h=json.load(g)['wall_physics']
 t=get('D_TRACE')
 est=h['causal_sensor_estimates'][-N-1:];stamps=h['sensor_samples'][-N-1:]
 frames=[];errors=[]
 for k,row in enumerate(t):
  s=row['source_s'];q=np.array(row['robot_q_rad']);v=np.array(row['robot_dq_rad_s'])
  p.data.qpos[p.robot_qpos_indices]=q;p.data.qvel[p.robot_dof_indices]=v;p.data.time=s
  mujoco.mj_fwdPosition(p.model,p.data);mujoco.mj_fwdVelocity(p.model,p.data)
  j=p.attachment_site_id;w,u=p._site_velocity(j)
  m=replace(m0,arrival_time_s=s,sample_time_s=s,robot_q_rad=q,robot_dq_rad_s=v,attachment_position_m=p.data.site_xpos[j].copy(),
    attachment_rotation_matrix=p.data.site_xmat[j].reshape(3,3).copy(),attachment_velocity_m_s=u,attachment_angular_velocity_rad_s=w,
    cuff_force_vector_n=np.array(row['measured_force_n']),cuff_moment_vector_nm=np.array(row['measured_moment_nm']),
    control_robot_q_rad=q.copy(),control_robot_dq_rad_s=v.copy(),control_velocity_sample_time_s=s)
  if k==0:
   for name in vars(m0) if hasattr(m0,'__dict__') else m0.__dataclass_fields__:
    if not np.array_equal(getattr(m,name),getattr(m0,name)):print('DIFF0',name,getattr(m,name),getattr(m0,name))
  y,it=observer.update(m,mo,human_model_version=('belief_'+str(belief.sequence)))
  a=est[k]
  assert s==stamps[k]['sample_time_s']==a['sample_time_s']==y.sample_timestamp_s==it.sample_timestamp_s==row['time_s']
  assert a['fast_motion_valid'] and a['human_motion_valid'] and not row['safety_reason']
  f=Frame(k,y,it,m,np.array(a['fast_motion_acceleration_rad_s2']),np.array(a['human_motion_acceleration_rad_s2']),stamps[k]['source_capture_ns'])
  frames.append(f)
  errors.append([k,max(abs(y.as_array()-row['estimated_state'])),max(abs(it.human_position_world_m-X[k,12:15])) if k<N-1 else 0,
    max(abs(m.attachment_position_m-X[k,57:60])) if k<N-1 else 0,max(abs(f.slow-row['observed_acceleration_rad_s2']))])
 np.savetxt('results/sensors.csv',errors,delimiter=',',header='k,state,point,attachment,slow',comments='')
 print('sensors',len(frames),np.max(errors,axis=0))
 assert np.max(np.array(errors)[:,1:])==0
 return frames
def frames():
 with open('raw/frames.pkl','rb') as f:return pickle.load(f)
def prior():
 a=q0['last_command']
 return pred.Command(a['joint_torque_command_nm'],a['force_total_n'],a['moment_total_nm'],q0['last_command_robot_position_m'])
def command(c,point):
 return pred.Command(c.joint_torque_command_nm,c.force_total_n,c.moment_total_nm,point)
def vec(c):return np.concatenate((c.tau,c.f,c.m,c.p))
class Feedback:
 def __init__(self):
  self.plant=sensor_plant()
  self.sup=Stage5LoadedTrackBrakeSupervisor()
  self.history=CommandResponseHistory()
  self.history.rows.extend(q0['command_response_history']['rows'])
  self.h=rt.HumanWaypointMPCShadowContractV1(spec,mo,alloc)
  from traction_mpc_stage5.full3d_adaptive_integration_v1.applied_reference_history import AppliedReferenceMotionHistory
  samples=q0['contract']['reference_motion_history']['samples'][-8:]
  t,x,v=samples[0]
  self.h.reference_motion_history=AppliedReferenceMotionHistory(lambda:float(self.plant.data.time),x,v,t)
  for t,x,v in samples[1:]:self.h.reference_motion_history.commit_applied(t,x,v)
  assert np.array_equal(self.h.position_gain,q0['contract']['position_gain']) and np.array_equal(self.h.velocity_gain,q0['contract']['velocity_gain'])
  self.pre=prior();self.pre_s=q0['last_command_source_sample_s'];self.pre_t=q0['last_command_receipt_physics_s']
 def commit(self,c,stamp,t,jet0):
  self.pre=c;self.pre_s=stamp;self.pre_t=t
  self.history.record(t,stamp,c.f,c.m,c.p,receipt_index=self.history.rows[-1]['receipt_index']+1)
  self.h.reference_motion_history.commit_applied(t,jet0[0],jet0[1])
 def calc(self,f,candidate,j):
  self.plant.data.time=f.t
  c=self.pre
  args=dict(plant=self.plant,contract=self.h,model=mo,model_sequence=belief.sequence,allocator=alloc,supervisor=self.sup,
    autonomous_recovery_options=q0['autonomous_recovery_options'],last_command=NS(force_total_n=c.f,moment_total_nm=c.m,joint_torque_command_nm=c.tau),
    last_command_robot_position_m=c.p,last_command_source_sample_s=self.pre_s,last_command_receipt_physics_s=self.pre_t,
    command_response_history=self.history,wall_session=True,incremental_clearance_history_initialized=True,
    monitor=NS(latest=NS(fast_motion_valid=True,sample_timestamp_s=f.t,fast_motion_acceleration_rad_s2=f.fast,fast_alignment_interval_s=f.t-self.pre_t)))
  v=replace(candidate,q_waypoint_rad=j[0],dq_waypoint_rad_s=j[1])
  old=np.cross;np.cross=pred.accel.cross
  try:
   a,mode,fil,unchanged,unsat,geom=compute(args,observation=f.obs,measurement=f.meas,interface=f.it,candidate=v,actuation_enabled=True)
  finally:np.cross=old
  if mode!='TRACK' or not unchanged or not unsat or not geom['feasible']:raise ValueError(str((mode,fil,unsat,geom)))
  return command(a,f.meas.attachment_position_m)
