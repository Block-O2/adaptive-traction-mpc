"""Fresh, physically supported session. No commissioning or recovery trajectory."""
from dataclasses import dataclass
from pathlib import Path
import os, json, select, inspect, pickle
import numpy as np
from common import rt, lab, baseline, fixed, store, out, Box, require, worker, now, stamp
from episode import PhysicalSession,synchronous,SimulationVersion
from fixture_c1 import instantiate,config as get_config,physical_guard
from startup_c3 import configure
from native_lane import NativeWatch
from livebind import bind_live
import prepared as pr, preparation
from traction_mpc_stage4.measurement import CausalMeasurementLayer,MeasurementCase
from traction_mpc_stage5.full3d_adaptive_integration_v1.applied_reference_history import AppliedReferenceMotionHistory
from traction_mpc_stage5.full3d_adaptive_integration_v1.fast_physics_monitor import FastTruePhysicsMonitor
from traction_mpc_stage5.full3d_adaptive_integration_v1.startup_alignment import StartupExecutionPoseAlignment,tool_increment_certificate
from traction_mpc_stage3.frames import RigidTransform

@dataclass(frozen=True)
class SessionModel:
    value:object
    def snapshot(self):return self.value

def bind_static(front,value):
    # The worker was forked with only the standard prior and an empty job list.
    # Bind before issuing any motion request. No plan, lease or actuation here.
    link=front.proc.link
    require(front.proc.pending is None and front.proc.counter==0,'STATIC_NOT_FIRST')
    b=pickle.loads(pickle.dumps(value,5))
    assert b.value_state_record()==value.value_state_record()
    bind_live(b)
    r=front.resources
    r.entry_bundle=pr.static()
    tok=dict(kind='static_configuration',key=lab.key)
    sha,_=link.submit(dict(token=tok,static_session=b))
    if not select.select([link.sock],[],[],30)[0]:raise RuntimeError('STATIC_NO_REPLY')
    a=link.try_recv()
    require(a and a['input_sha']==sha and a['pid']==link.pid and a['token']==tok,'STATIC_IPC')
    if 'error' in a:raise RuntimeError(a['stack'])
    require(a['confirmed_key']==lab.key and a['mapper']==pr.mapper_id,'STATIC_CONFIG_MISMATCH')
    store('config_ack.json',a)
    worker.apply_arm(5)
    r.initial=preparation.entry_split()
    preparation.identity_setup(r)
    return b

def make_runtime(front,p,c,arm,options):
    spec=lab.spec
    start=np.array(spec.start_return_target_rad)
    from c2_inputs import measurement
    measure=CausalMeasurementLayer(measurement(),p.observe())
    y=measure.current
    obs=rt.InterfaceAwareHumanStateObserver()
    prior=lab.belief
    o,it=obs.update(y,prior.human_model(),human_model_version='population_prior_v1')
    static,calc,carry=configure(prior,start,it,arm)
    raw=static
    store('static.json',dict(prior=prior.value_state_record(),prior_state=o.as_array(),calculation=calc,
        model=raw.value_state_record(),static=static.value_state_record(),sample=vars(y)))
    b=bind_static(front,raw)
    model=lab.mo
    h=rt.HumanWaypointMPCShadowContractV1(spec,model,lab.alloc)
    pose=RigidTransform(y.attachment_rotation_matrix,y.attachment_position_m)
    target=h.prepare(support_ref('receipt0',spec)).execution_target.robot_cuff_target.world_from_cuff
    if arm=='split':
        from startup_c3 import balance_feedback
        # Numeric preview from encoder measurements, with zero feed-forward.
        fb=p.preview_measured_executable_command(y,target.translation,np.zeros(3),target.rotation,
                                                np.zeros(3),np.zeros(6))
        carry,meta=balance_feedback(carry,model.geometry,start,y,it,fb)
        store('carry.json',meta)
    align=StartupExecutionPoseAlignment.from_measurement(y,target)
    geom=tool_increment_certificate(pose,target)
    require(geom['feasible'] and options['startup_execution_pose_alignment'],'SUPPORT_TARGET_GEOMETRY')
    # Zero is the genuine ongoing load-bearing command, installed before the
    # first sample. Its stationary target is the measured pose (see fixture).
    require(y.new_sample and y.sample_time_s==p.data.time==0 and np.array_equal(c.joint_torque_command_nm,p.data.ctrl[p.actuator_ids]),'SUPPORT_0')
    setup=dict(source_sample_time_s=0.,receipt_index=0,mode='TRACK',selected_command_force_total_n=c.force_total_n.copy(),
        selected_command_moment_total_nm=c.moment_total_nm.copy(),command_source_robot_point_m=y.attachment_position_m.copy(),
        command_torque_nm=c.joint_torque_command_nm.copy(),q_ref_rad=start,dq_ref_rad_s=np.zeros(2),
        reference_effective_physics_s=0.,robot_target_position_m=pose.translation,robot_target_rotation=pose.rotation,
        robot_target_geometry=tool_increment_certificate(pose,pose),scope='existing supported assembly, measured site hold')
    history=lab.CommandResponseHistory()
    history.record(0.,y.sample_time_s,c.force_total_n,c.moment_total_nm,y.attachment_position_m,receipt_index=0)
    monitor=FastTruePhysicsMonitor()
    for field in ('step_count','interface_load_observation_count','maximum_interface_force_n','maximum_interface_moment_nm',
            'minimum_clearance_m','boundary_observation_count','shank_bed_contact_steps','rom_violation_steps','missing_interface_load_observation_count'):
        a=getattr(monitor,field,None)
        if isinstance(a,dict):a['STATIC_SUPPORT']=a['COMMISSIONING']
    d=dict(plant=p,support_carry=carry,execution_mode='SCIENTIFIC_SIMULATION',autonomous_recovery_options=options,measurement_layer=measure,
        observer=obs,contract=h,model=model,model_sequence=b.sequence,allocator=lab.alloc,supervisor=lab.Stage5LoadedTrackBrakeSupervisor(),
        authority=rt.HumanMotionAccelerationAuthorityV1(spec.task_joint_acceleration_limit_rad_s2),
        monitor=rt.SplitAccelerationMonitorV1(),true_physics_monitor=monitor,command_response_history=history,
        last_command=c,last_command_robot_position_m=y.attachment_position_m.copy(),last_command_source_sample_s=y.sample_time_s,
        last_command_receipt_physics_s=0.,last_aligned_robot_reference=pose,offline_support_setup=setup,
        startup_alignment=align,startup_alignment_active=True,startup_alignment_record=align.record(),startup_alignment_geometry_checks=[geom])
    # A genuine TRACK commit consumes this pending transition. No direct write
    # to the alignment flag. Compare the full robot target on every later tick.
    d['alignment_remove_pending']=dict(sample_time_s=0.,reason='measured load to supported target',certificate=geom)
    return d

def support_ref(label,spec):
    return rt._candidate(label,rt.TaskPhase.OUTBOUND,np.array(spec.start_return_target_rad),np.zeros(2),spec,
                         rt.WaypointExecutionContext.STARTUP_SUPPORT)

def session(front,d):
    w=PhysicalSession(front,d)
    require(not w.steps and len(w.phase_records)==1 and not w.samples,'NEW_SESSION_ONLY')
    w.phase_records[0]['phase']='STATIC_SUPPORT'
    d['wall_session']=front.resources.owner.wall=w
    def version():
        return SimulationVersion(episode_epoch=str(out.resolve()),state_version=w.steps+len(w.samples),physics_step=w.steps,
            sim_time_s=float(w.plant.data.time),phase_version=len(w.phase_records)-1+int(d.get('task_phase_version',0)),
            human_model_version=str(d['model_sequence']),reference_version=str(len(w.applied_commands)))
    d['plan_lifecycle']=front.resources.owner.plan=synchronous(w,version_provider=version,process_worker=False,host_delay_s=0.)
    w.capture(initial=True)
    a=w.applied_commands[0]
    d['contract'].reference_motion_history=AppliedReferenceMotionHistory(lambda:float(w.plant.data.time),
        a['q_ref_rad'],a['dq_ref_rad_s'],a['reference_effective_physics_s'])
    return w

# Same frozen predicate, with only its phase selector generalized. Every row
# below comes from a committed, stationary support command.
text=inspect.getsource(rt.stationary_emitted_boundary)
assert text.count('"COMMISSIONING"')==1
ns=dict(rt.stationary_emitted_boundary.__globals__)
exec(text.replace('"COMMISSIONING"','"STATIC_SUPPORT"'),ns)
full_stationary=ns['stationary_emitted_boundary']

def stationary(trace,emitted,duration):
    # Memoize exactly repeated inputs, including the pose used by the rotation
    # logarithm. Recompute the full original predicate for any nonidentical row.
    if len(emitted)<2 or len(emitted)!=len(trace) or duration!=1.:
        return full_stationary(trace,emitted,duration)
    ref=emitted[-1]['pose']
    def identity(a):
        return a.dtype.str,a.shape,a.tobytes()
    def pose(v):
        return identity(v.translation),identity(v.rotation)
    sig=pose(ref)
    for v in emitted:
        if pose(v['pose'])!=sig or v['mode']!='TRACK' or identity(v['twist'])!=zero_twist:
            return full_stationary(trace,emitted,duration)
    # Keep the original suffix scan and all q/dq/ddq comparisons. For identical
    # Cartesian inputs the maximum over n copies equals the maximum over two.
    ans=full_stationary(trace,emitted[-2:],duration)
    ans['emitted_pose_samples']=len(emitted)
    return ans
zero_twist=(np.dtype('float64').str,(6,),np.zeros(6).tobytes())


def sample(d,spec,clearance,cfg):
    w=d['wall_session'];p=w.plant
    _,m=w.boundary()
    if w.steps and hasattr(w,'veto'):
        o,it,mm,zz=w.veto.last
        require(m is mm and it is d['observer']._last and zz is d['monitor'].latest and
                o.human_model_version=='belief_'+str(d['model_sequence']) and w.driver.measured[1] is d['model'],'SUPPORT_BINDING')
        if w.driver.crosscheck:
            v,s=d['observer'].update(m,d['model'],human_model_version=o.human_model_version)
            require(s is it and np.array_equal(v.as_array(),o.as_array()),'SUPPORT_OBSERVER')
    else:o,it=d['observer'].update(m,d['model'],human_model_version='belief_'+str(d['model_sequence']))
    z=d['monitor'].latest
    x=o.as_array()
    require(m.new_sample and z.sample_timestamp_s==o.sample_timestamp_s==m.sample_time_s==p.data.time,'SUPPORT_FRESH')
    a=d['authority'].evaluate(z)
    require(not a.violation,str(a.abort_reason))
    bad=rt.task_limit_violation(spec,x[:2],x[2:],z.human_motion_acceleration_rad_s2,acceleration_authority_valid=z.human_motion_valid)
    require(not bad,str(bad))
    require(np.linalg.norm(it.measured_force_world_n)<=cfg['cuff_force_limit_n'] and
            np.linalg.norm(it.measured_moment_world_nm)<=cfg['cuff_moment_limit_nm'],'SUPPORT_LOAD')
    bounds=p.model.jnt_range[p.robot_joint_ids]
    require(np.all(abs(m.robot_dq_rad_s)<=rt.CR12_VELOCITY_LIMITS_RAD_S) and
            np.all((m.robot_q_rad>=bounds[:,0])&(m.robot_q_rad<=bounds[:,1])),'ROBOT_LIMIT')
    sleeve=clearance.envelope.measured_sleeve_gap(it.human_position_world_m,it.human_rotation_world)
    gap=clearance.evaluate(x[:2])
    if not (sleeve>=-1.e-9 and gap>=0):
        store('clearance_failure.json',dict(time=m.sample_time_s,measured_sleeve=sleeve,session=gap,
              shank=clearance.shank_contract.evaluate(x[:2]),rigid=clearance.envelope.margins(x[:2])))
        raise RuntimeError('SUPPORT_CLEARANCE')
    return m,o,it,z

def verify_support(d,loc):
    w=d['wall_session'];z=d['monitor'].latest;h=d['contract'].reference_motion_history
    rec=d['support_entry'];last=w.applied_commands[-1]
    require('active_recovery_result' not in d and w.active and not w.limit_violations and not d.get('stage1g_owner_revoked')
        and not d.get('alignment_remove_pending') and not d['startup_alignment_active'] and not d.get('plan_to_activate')
        and not d.get('model_transfer') and rec['stationary']['stationary_verified'] and loc['task_state'].start_validated
        and rec['dwell']>=rec['required_dwell']-1e-12 and h.status(w.plant.data.time).valid
        and z.fast_motion_valid and z.human_motion_valid and not d['authority'].evaluate(z).violation
        and z.sample_timestamp_s==w.plant.data.time==loc['observation'].sample_timestamp_s
        and last['receipt_index']==w.active_receipt_index==rec['receipts']==len(w.applied_commands)-1
        and last['applied'] and last['native_steps']==0 and last['ack_ns']>=last['installed_ns']>=last['permit_ns']
        and last['effect_step']==w.steps==20*rec['receipts'] and last['supervisor_mode']=='TRACK'
        and np.array_equal(last['command_torque_nm'],w.plant.data.ctrl[w.plant.actuator_ids])
        and d['command_response_history'].rows[-1]['receipt_index']==rec['receipts']
        and rec['key']==lab.key and np.array_equal(loc['reference_state'],np.r_[last['q_ref_rad'],last['dq_ref_rad_s']]),
        'STATIC_ENTRY_EVIDENCE')

def run(front,callback,d,cfg):
    p=d['plant']
    spec=lab.spec;cl=lab.cl;h=d['contract']
    front.conf=cfg;front.tspec=spec;front.clear=cl;front.dwell=None
    front.resources.task_assets=front.resources.asset_class(p)
    g=physical_guard(p,d['last_command'])
    store('boundary.json',dict(qacc=p.data.qacc,contacts=p.data.ncon,
        gap= [p.data.geom_xpos[i,2]-p.data.geom_xpos[p.bed_geom_id,2]-p.model.geom_size[i,1]*abs(p.data.geom_xmat[i,8])
             -p.model.geom_size[i,0]*(1 if cap else np.sqrt(max(0.,1-p.data.geom_xmat[i,8]**2)))
             for i,cap in zip(g.ids,g.capsules)]))
    watch=NativeWatch(g,front.resources.fun,1,True)
    duration=cfg['commissioning_reference']['settle_duration_s']
    dwell=json.loads(Path(__file__).with_name('dev_a_recovery.json').read_bytes())['settle_persistence_s']
    n=1+int(round(duration/.005))
    require(duration==1 and dwell==.02 and n==201,'REGISTERED_WINDOWS')
    from transition import Transition
    from hold_c1 import hold
    if not os.environ.get('C1_EARLY_MOTION'):
        front.scoped=hold
    front.transition=Transition(h,lab.human,lab.belief,d['last_aligned_robot_reference'])
    from rt_numeric import Observer,Support,Rapid
    front.numeric=Observer(d['observer'],front.resources.lib,front.resources.oracle)
    d['observer']._invert_measurement=front.numeric.invert
    front.resources.rapid=Rapid(front.resources.lib,front.resources.oracle)
    front.support_map=Support(front.transition,support_ref('warm',spec))
    front.resources.pair_with(cl.envelope)
    trace=[];emitted=[]
    from rt_assets import AssetSlot
    front.asset_slot=AssetSlot()
    front.deferred={}
    w=session(front,d)
    require(p is w.plant and w.steps==0 and p.data.time==0 and not front.engine.active,'BOOT_HANDOVER')
    watch.check()
    front.deferred['zero.json']=g.native[0]
    front.stationary_audit=[]
    
    for k in range(n+1):
        m,o,it,z=sample(d,spec,cl,cfg)
        x=o.as_array()
        if k==0:front.deferred['initial_estimate.json']=dict(state=x.copy(),gap=cl.evaluate(x[:2]),rigid=cl.envelope.margins(x[:2]))
        if rt.at_goal(spec,x[:2],x[2:],spec.start_return_target_rad) and z.fast_motion_valid and z.human_motion_valid:
            if front.dwell is None:front.dwell=m.sample_time_s
        else:front.dwell=None
        if k==n:break
        # Causal prepare / D one-shot static map reuse only. No new actuator authority.
        c=support_ref(f'support_{k}',spec)
        if k==n-11:front.preassemble(h,lab.belief,cl)
        if k==n-2:front.transition.request()
        if k==n-1:
            first=stationary(trace,emitted,duration)
            require(first['stationary_verified'],'NONSTATIONARY_SUPPORT')
            mapped=front.transition.old_mapping(h,c,stationary=True,prior=h.human_model is d['model'],oracle=front.crosscheck)
            front.stationary_audit.append((trace[:],emitted[:],duration,first))
        elif k==n-2:mapped=None
        else:mapped=front.support_map.prepare(h,c,front.crosscheck)
        front.e.update(terminal_pending=True,handoff_due=k==n-1)
        cmd,result=front.execute_interval(d,observation=o,interface=it,measurement=m,candidate=c,
            mapped_override=mapped,actuation_enabled=True)
        a=w.applied_commands[-1]
        require(d['last_action_executable_verified'] and a['applied'] and a['receipt_index']==k+1 and a['mode']=='TRACK'
                and a['ack_ns'] and a['reference_effective_physics_s']==p.data.time,
                'SUPPORT_COMMAND')
        emitted.append(d['emitted_robot_reference_history'][-1])
        trace.append(dict(stage='STATIC_SUPPORT',time_s=a['reference_effective_physics_s'],q_ref_rad=a['q_ref_rad'],
            dq_ref_rad_s=a['dq_ref_rad_s'],ddq_ref_rad_s2=np.zeros(2))) # analytic constant target only
    hist=h.reference_motion_history
    continuity=stationary(trace,emitted,duration)
    require(len(trace)==n and trace[-1]['time_s']-trace[0]['time_s']>=duration-1e-10 and
            all(a['native_steps']==20 for a in w.applied_commands[:-1]) and
            continuity['stationary_verified'] and front.dwell is not None and
            all(e['decision']=='ELIGIBLE' for e in front.edge_checks) and len(front.edge_checks)==n,'SUPPORT_DWELL')
    front.success_edge(d,m,o,it)
    observation,_=front.reuse_final(d,m,d['model'])
    task=rt.start_episode(spec,x[:2],x[2:],z.human_motion_acceleration_rad_s2,acceleration_authority_valid=z.human_motion_valid)
    d['support_entry']=dict(stationary=continuity,receipts=n,dwell=m.sample_time_s-front.dwell,required_dwell=dwell,
        key=lab.key,alignment=d['startup_alignment_record'],history=vars(hist.status(p.data.time)),monitor=vars(z),
        fast_checks=len(front.edge_checks),start=x,steps=w.steps,source=m.sample_time_s)
    loc=dict(runtime=d,observation=observation,spec=spec,task_state=task,updater=SessionModel(lab.belief),clearance=cl,
             reference_state=np.concatenate(hist.last_reference()[:2]),config=cfg)
    verify_support(d,loc)
    front.stationary_audit.append((trace,emitted,duration,continuity))
    front.deferred.update({'support_receipts.json':w.applied_commands[:-1]+[w.applied_commands[-1].copy()],
       'static_samples.json':w.sampled_estimates[:],'handoff.json':d['support_entry']})
    w.set_phase('TASK',30.)
    d['true_physics_monitor'].stage='TASK'
    d['true_physics_monitor'].observe(p,integrated_step=False)
    return callback(loc)

def start(front,callback):
    fixed()
    require(front.mode in ('science','diagnostic','enforce') and front.pace==(front.mode!='science')
        and front.strict==(front.mode=='enforce') and os.environ.get('RT_SIM')==front.mode
        and out.resolve().parent.parent==Path.cwd()/'runs' and out.parent.name=='D2','ISOLATED_CLOCK')
    # File and import checks belong to startup, before the session clock.
    import cd_switch
    front.cd_authorized=False
    if os.environ.get('CD_MODE')=='write':
        from release import authorize
        authorize()
        front.cd_authorized=True
    options=baseline.params()['autonomous_recovery_options']
    assert options==lab.q0['autonomous_recovery_options'] and options['incremental_window_wrench_baseline']
    rt.validate_recovery_options(options)
    store('options.json',options)
    front.initial_maps=[];front.edge_checks=[];front.tap=None
    try:
        p,c=instantiate(os.environ['C1_PERSON'],float(os.environ['C1_SCALE']))
        d=make_runtime(front,p,c,os.environ['C1_ARM'],options)
        if os.environ['C1_SHADOW']=='on':
            from tap_c1 import Tap
            front.tap=Tap()
        return run(front,callback,d,get_config())
    finally:
        if hasattr(front,'support_map'):
            store('numerics.json',dict(observer=front.numeric.count,support=front.support_map.hits,
                fast=front.resources.rapid.count,oracle=front.resources.oracle))
        if hasattr(front,'asset_slot'):front.asset_slot.close()
        if hasattr(front,'settle') and hasattr(front,'E'):
            store('settle.json',dict(begin=front.settle[0],end=front.settle[1],epoch=front.E))
        if front.tap is not None:front.tap.close()
        for n,v in getattr(front,'deferred',{}).items():store(n,v)
        for t,e,duration,result in getattr(front,'stationary_audit',[]):
            require(full_stationary(t,e,duration)==result,'STATIONARY_ORACLE')
        if hasattr(front,'w'):
            store('phases.json',front.w.phase_records)
            if not front.entered:
                store('partial_support.json',front.w.applied_commands)
                store('partial_monitor.json',front.w.sampled_estimates)
        store('end_host.json',stamp())
