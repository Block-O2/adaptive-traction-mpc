"""SYNTHETIC moving-reference fixture in original nonstepping native runtime.

No Human reset beyond registered initialization; no MuJoCo integration. Prior
reference/monitor windows are explicit software fixtures, never real receipts.
"""
import bootstrap
from pathlib import Path
from dataclasses import replace
import sys,json,time,traceback
import numpy as np,mujoco
from fixtures import native_context
from traction_mpc_stage5.full3d_adaptive_integration_v1 import runtime as rt
from traction_mpc_stage5.fresh_qualification_v1.scenario import hidden_plant
from traction_mpc_stage5.high_rom_v1 import deployable_prior
from traction_mpc_stage5.full3d_adaptive_integration_v1.online_reference import OnlineReferenceOwner
from traction_mpc_stage5.full3d_adaptive_integration_v1.applied_reference_history import AppliedReferenceMotionHistory
from traction_mpc_stage5.full3d_adaptive_integration_v1.command_response_history import CommandResponseHistory
from traction_mpc_stage5.task import TaskPhase
from phase_coordinates import State,Phase
from coupled_witness import make_witness
from native_integration import schedule,model_key
from exact_runtime_reference import convert
from event_coverage import prepare_events
from native_moving_transaction import MovingTransaction
from time_adapter import from_scheduler
out=Path(sys.argv[1]);R=bootstrap.R
def dump(n,x):(out/n).write_text(json.dumps(x,indent=2,default=lambda x:x.tolist() if isinstance(x,np.ndarray) else x.item() if isinstance(x,np.generic) else str(x)))
def forbidden(*a,**k):raise RuntimeError('PHYSICS_FORBIDDEN_NATIVE_FAULT_PROBE')
for name in ('mj_step','mj_step1','mj_step2'):setattr(mujoco,name,forbidden)
contract=json.loads((R/'stages/stage5_personalized_motion_learning/docs/adaptive_human_online_interface_v1/EXPERIMENT_CONTRACT.json').read_text());options=json.loads((R/contract['options_path']).read_text());human,geometry,spec,_=hidden_plant(contract['cases'][0]['case'])

def fixture(name, returning=False):
    pose=np.deg2rad([55.,10.]) if returning else np.array(spec.start_return_target_rad)
    runtime=rt._initialize_loaded_runtime('stage1g_software_fixture',pose,spec=spec,physical_human=human,physical_geometry=geometry,control_human=deployable_prior(),startup_execution_pose_alignment=options['startup_execution_pose_alignment'],exact_cached_plant=options['exact_cached_plant'])
    b,_,old,lim=native_context();sch=from_scheduler(old);runtime['autonomous_recovery_options']=dict(options);runtime['model']=b.human_model();runtime['model_sequence']=b.sequence;runtime['contract'].human_model=runtime['model'];sch.human_model=runtime['model']
    # No executor worker is needed for synchronous zero-step fixture.
    runtime['autonomous_recovery_options']['planner_process_worker']=False
    # Synthetic positive replay clock, no integration and no physical claim.
    runtime['plant'].data.time=1.
    life=rt._start_scientific_session_epoch(runtime,out/name,None,0.,pose,False)
    wall=runtime['wall_session'];wall.next_control_tick=lambda:None
    measurement=runtime['measurement_layer'].current;obs,iface=runtime['observer'].update(measurement,runtime['model'],human_model_version=f'belief_{b.sequence}')
    v=np.array([-.02,0.] if returning else [.02,.03]);a=np.array([-.1,0.] if returning else [.1,.2]);q=obs.as_array()[:2];epoch=float(runtime['plant'].data.time)
    runtime['monitor']=rt.SplitAccelerationMonitorV1()
    for t in np.arange(epoch-.025,epoch+.001,.005):
        split=runtime['monitor'].update(sample_timestamp_s=float(t),estimated_dq_rad_s=obs.as_array()[2:],cuff_force_world_n=iface.measured_force_world_n,cuff_moment_world_nm=iface.measured_moment_world_nm,interface_translation_human_m=iface.displacement_human_m,interface_velocity_human_m_s=iface.velocity_human_m_s,interface_rotation_human_rad=iface.rotation_error_human_rad,interface_angular_velocity_human_rad_s=iface.angular_velocity_human_rad_s,command_wrench_world=runtime['last_command'].wrench_total_world,robot_joint_torque_command_nm=runtime['last_command'].joint_torque_command_nm)
    hist=AppliedReferenceMotionHistory(lambda:float(runtime['plant'].data.time),q-.025*v,v-.025*a,epoch-.025)
    for t in (-.020,-.015,-.010,-.005,0.):hist.commit_applied(epoch+t,q+t*v+.5*t*t*a,v+t*a)
    runtime['contract'].reference_motion_history=hist
    response=CommandResponseHistory();cmd=runtime['last_command'];response.record(epoch-.025,epoch-.025,cmd.force_total_n,cmd.moment_total_nm,measurement.attachment_position_m,receipt_index=0);runtime['command_response_history']=response
    taskphase=TaskPhase.RETURN if returning else TaskPhase.OUTBOUND; goal=np.array(spec.start_return_target_rad if returning else spec.outbound_goal_target_rad); ph=Phase(q,goal); p=make_witness(State([0,0],ph.sign*v,ph.sign*a),np.array([.05,0.] if returning else [.05,.06]),.1,ph,lim,checked=False);s=convert(schedule(p,ph,taskphase));owner=OnlineReferenceOwner((q,v,a),epoch_s=epoch);tx=MovingTransaction(runtime,owner,sch,b);cov=None
    req=life.request('SYNTHETIC_NATIVE_MOVING_FAULT',measurement.sample_time_s,asynchronous=False);life.compute(req,lambda:None)
    kwargs=dict(epoch=epoch,observation=obs,interface=iface,measurement=measurement,observed_a=split.human_motion_acceleration_rad_s2,acceleration_valid=split.human_motion_valid,phase_elapsed_s=0.,phase=taskphase,expected_key=model_key(b,sch.clearance_evaluator),coverage=cov)
    return runtime,life,wall,tx,req,s,kwargs

