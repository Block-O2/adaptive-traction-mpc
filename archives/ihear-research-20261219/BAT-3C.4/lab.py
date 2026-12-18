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
sys.path[:0]=[str(C.resolve())]
assert 'P44_ID_ON' not in os.environ and os.environ['P5_ARM']=='C3'
# Only the registered model builder from Gate A. The original Gate A perf harness
# has its own CPU-2 precondition and BAT-1 decision loads. Neither is run here.
src=(C/'frozen.py').read_text()
exec(compile('from pathlib import Path\nfrom types import SimpleNamespace\nimport pickle\nR=Path.cwd().parent\n'+
 src[src.index("r=R/'scratch/"):src.index('records=read(')],'<3C model>', 'exec'))
import channel,bridge
from bridge import jet,clean
from native_integration import model_key
from traction_mpc_stage5.full3d_adaptive_integration_v1.fast_plant import CachedStage5CR12SensorBoundaryPlant
from traction_mpc_stage5.loaded_supervisor import Stage5LoadedTrackBrakeSupervisor
from traction_mpc_stage5.controller_interface import InterfaceAwareHumanStateObserver
from traction_mpc_stage5.full3d_adaptive_integration_v1.command_response_history import CommandResponseHistory
from traction_mpc_stage4.measurement import ControllerMeasurement
import tick42
sys.path.insert(0,str(E.resolve()))
import base
from base import snapshot,revive,get,save,load,clock
from timers import mark,span,put
sys.path.insert(1,str(D.resolve()))
import predict as pred
np.cross=pred.accel.base_cross
assert Path(bridge.__file__).resolve()==(C/'bridge.py').resolve()
assert (C/'bridge.py').read_bytes()==(D/'bridge.py').read_bytes()
key=model_key(belief,cl)
assert str(key)==get('identity')['key']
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
o=snapshot()
q0=o['runtime']
assert np.array_equal(o['integration'],np.load(A/'handoff.npy'))
assert not q0.get('model_transfer') and not q0['startup_alignment_active']
def sensor_plant():
 p=CachedStage5CR12SensorBoundaryPlant(human,geometry=geometry)
 p.neutral_robot_q=q0['plant']['neutral_robot_q'].copy()
 p.translational_velocity_feedback_source=q0['plant']['translational_velocity_feedback_source']
 assert np.array_equal(p.attachment_from_cuff.translation,q0['plant']['attachment_from_cuff']['translation'])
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
  y,it=observer.update(m,mo,human_model_version='belief_351')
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
  args=dict(plant=self.plant,contract=self.h,model=mo,model_sequence=351,allocator=alloc,supervisor=self.sup,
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
