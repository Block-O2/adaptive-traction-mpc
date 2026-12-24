from __future__ import annotations
from common import lab
from common import Box, importlib, now, np, patch, pickle, require, rt, select
from preparation import Q, exactjet, key, seal
from traction_mpc_stage5.full3d_adaptive_integration_v1.runtime import AdaptiveMechanicsScreenV22, Any, CombinedRigidTableClearanceV1, HumanWaypointMPCShadowContractV1, RobotCuffPoseBridge, SessionClearanceContract, TaskPhase, WaypointExecutionContext, _candidate, build_stage5_loaded_execution_context, choose_feedback_commissioning_target, in_original_terminal_box, mapped_with_bridge, screen_cartesian_bridge

import prepared as pr
from prepared import planned
terminal=importlib.import_module(rt.__package__+'.terminal_reference').select_robust_terminal_reference
worker_plant=None
C_KEYS='spec envelope commissioning_waypoints prescribed_commissioning_waypoints segment segment_duration recovery_options observation'
R_KEYS='spec scheduler clearance belief target_model reference_q reference_dq reference_ddq now_s start_time_s timeout_s minimum_duration_s phase model_activated coordinate_handoff recovery_reference_target target_observation target_interface old_robot_cuff_pose measurement'
SHOW_KEYS='spec new_contract reference_q reference_dq reference_ddq target_observation target_interface measurement target_model runtime plant bridge label'
def pick(names,scope):
    return {name:scope[name] for name in names.split()}

def describe(p):
    def vec(x):return (x.shape,x.dtype.str,x.tobytes())
    return seal((vec(p.attachment_from_cuff.translation),vec(p.attachment_from_cuff.rotation),vec(p.neutral_robot_q),
                 p.translational_velocity_feedback_source,vec(p.torque_limits_nm),type(p._measured_robot_model).__name__,
                 type(p._control_velocity_robot_model).__name__))

def proof_input(d):
    # Include every parameter used to map a static reference. A live observer
    # and measured interface are purposely not inputs to this static object.
    return seal((d['reference_q'],d['reference_dq'],d['reference_ddq'],d['belief'],
            d['runtime']['allocator'],d['spec'],d['old_robot_cuff_pose'],d['target_model'],
            d['model_activated'],d['recovery_reference_target']))
def commission(spec,envelope,commissioning_waypoints,prescribed_commissioning_waypoints,segment,segment_duration,recovery_options,observation,runtime):
    commissioning_terminal_selection = None
    prescribed_next = prescribed_commissioning_waypoints[segment + 1]
    if (recovery_options.get("commissioning_terminal_center",False)
            and segment == len(commissioning_waypoints)-2):
        from traction_mpc_stage5.full3d_adaptive_integration_v1.terminal_reference import select_robust_terminal_reference
        commissioning_clearance = CombinedRigidTableClearanceV1(
            SessionClearanceContract(runtime["model"].geometry),envelope,
            use_monotonic_certificate=bool(recovery_options.get("monotonic_clearance_certificate",False)))
        commissioning_terminal_selection = select_robust_terminal_reference(
            spec=spec,goal=np.asarray(prescribed_next),clearance=commissioning_clearance,
            origin=np.asarray(commissioning_waypoints[segment]))
        if commissioning_terminal_selection["feasible"]:
            prescribed_next=commissioning_terminal_selection["reference_target_rad"]
    selection = choose_feedback_commissioning_target(
        envelope=envelope,
        reference_origin_q_rad=commissioning_waypoints[segment],
        estimated_current_q_rad=observation.as_array()[:2],
        prescribed_previous_q_rad=prescribed_commissioning_waypoints[segment],
        prescribed_next_q_rad=prescribed_next,
        q_bounds_rad=spec.q_bounds_rad,
        velocity_limits_rad_s=spec.task_joint_velocity_limit_rad_s,
        acceleration_limits_rad_s2=spec.task_joint_acceleration_limit_rad_s2,
        duration_s=segment_duration,
        final_return=segment == len(commissioning_waypoints) - 2,
    )
    if commissioning_terminal_selection is not None and selection["feasible"]:
        # The legacy selector may move its input during hip-lift search.
        # Recheck the actual endpoint, not merely the proposed center.
        final_target=np.asarray(selection["target_q_rad"])
        delta=final_target-np.asarray(commissioning_waypoints[segment])
        unit_coefficients=delta[:,None]*np.array([0.,0.,0.,10.,-15.,6.])
        unit_coefficients[:,0]=commissioning_waypoints[segment]
        final_lower=float(commissioning_clearance.certified_minimum(unit_coefficients,1.))
        box_ok=in_original_terminal_box(spec,final_target,np.asarray(prescribed_commissioning_waypoints[segment+1]))
        verification={"inside_original_return_box":box_ok,"combined_continuous_lower_m":final_lower,
            "floor_m":commissioning_terminal_selection["floor_m"],"actual_final_target_rad":final_target.copy()}
        commissioning_terminal_selection["actual_selected_endpoint_verification"]=verification
        if not box_ok or final_lower<commissioning_terminal_selection["floor_m"]:
            selection["feasible"]=False
            selection["attempts"].append({"feasible":False,"reason":"FINAL_COMMISSIONING_CENTER_CERTIFICATE_FAILED",**verification})
    return selection,commissioning_terminal_selection

def restore(spec,scheduler,clearance,belief,target_model,reference_q,reference_dq,reference_ddq,now_s,start_time_s,timeout_s,minimum_duration_s,phase,model_activated,coordinate_handoff,recovery_reference_target,target_observation,target_interface,old_robot_cuff_pose,measurement,runtime,plant,count):
    result={'segments':range(count)}
    zeros=np.zeros(2)
    new_contract=HumanWaypointMPCShadowContractV1(spec,target_model,runtime['allocator'])
    mechanics_screen=AdaptiveMechanicsScreenV22()
    attempts: list[dict[str, Any]] = []
    selected: tuple[Any, Any, Any, Any] | None = None
    # The full symmetric correction is the first choice.  If that
    # lies outside the *unchanged* task/ROM/clearance/mechanics set,
    # contract toward the registered start.  Every rejection is
    # visible; no physical/safety check is removed or softened.
    fractions = (1.0, 0.5, 0.25, 0.125, 0.0) if phase == "CAPTURE" else (0.0,)
    for fraction in fractions:
        target_q = (recovery_reference_target + fraction *
                    (recovery_reference_target - target_observation.as_array()[:2])
                    if phase == "CAPTURE" else recovery_reference_target.copy())
        label = f"recovery_{phase.lower()}_{len(result['segments']):02d}_f{fraction:g}"
        planned_candidate = _candidate(
            label, TaskPhase.RETURN, target_q, zeros, spec,
            WaypointExecutionContext.ACTIVE_RECOVERY,
        )
        attempt = {
            "label": label, "correction_fraction": fraction,
            "target_q_rad": target_q.copy(),
            "origin_clearance_m": float(clearance.evaluate(reference_q)),
            "target_clearance_m": float(clearance.evaluate(target_q)),
        }
        try:
            shortest = scheduler.plan_reference_contract(
                current_q_hat_rad=reference_q,
                current_dq_hat_rad_s=reference_dq,
                candidate=planned_candidate,
                phase_elapsed_s=0.0,
            )
            planned_duration_s = max(shortest.duration_s, minimum_duration_s)
            schedule = scheduler.plan_fixed_duration_reference_contract(
                current_q_hat_rad=reference_q,
                current_dq_hat_rad_s=reference_dq,
                candidate=planned_candidate,
                duration_s=planned_duration_s,
                phase_elapsed_s=0.0,
            )
            screen = mechanics_screen.evaluate(belief, planned_candidate, schedule)
            if not screen["feasible"]:
                raise ValueError(str(screen["rejection_reason"]))
            if now_s + schedule.duration_s > start_time_s + timeout_s + 1e-12:
                raise ValueError("recovery segment exceeds registered phase timeout")
            bridge = None
            if phase == "CAPTURE" and not model_activated:
                terminal_pose = new_contract.prepare(planned_candidate).reference.world_from_cuff
                bridge = RobotCuffPoseBridge(
                    old_robot_cuff_pose, terminal_pose, schedule.duration_s
                )
                if coordinate_handoff or runtime.get("startup_alignment") is not None:
                    bridge_screen = screen_cartesian_bridge(bridge, schedule, clearance.envelope)
                    attempt["cartesian_bridge_geometry"] = bridge_screen
                    if not bridge_screen["feasible"]:
                        raise ValueError("CARTESIAN_BRIDGE_GEOMETRY_SCREEN_REJECTED")
                    origin_candidate = _candidate(label+"_activation_preview", TaskPhase.RETURN,
                        reference_q, reference_dq, spec, WaypointExecutionContext.ACTIVE_RECOVERY)
                    origin_mapped = mapped_with_bridge(new_contract.prepare(origin_candidate),
                        origin_candidate, reference_q, reference_dq, reference_ddq, bridge, 0.0)
                    preview_context = build_stage5_loaded_execution_context(
                        plant=plant, measurement=measurement, observation=target_observation,
                        interface_state=target_interface, human_model=target_model,
                        cuff_allocator=runtime["allocator"], target=origin_mapped.execution_target)
                    estimated = target_observation.as_array()
                    acceleration = (new_contract.position_gain*(reference_q-estimated[:2])
                                    + new_contract.velocity_gain*(reference_dq-estimated[2:]))
                    action = target_model.inverse_dynamics(estimated[:2], estimated[2:], acceleration)
                    preview = preview_context.preview_command_batch(action[None, :])
                    initial_preview = {
                        "scope": "current measured activation boundary only; every subsequent interval retains supervisor",
                        "force_n": float(np.linalg.norm(preview.force_total_n[0])),
                        "moment_nm": float(np.linalg.norm(preview.moment_total_nm[0])),
                        "torque_fraction": float(np.max(np.abs(preview.unclipped_joint_torque_nm[0])/plant.torque_limits_nm)),
                    }
                    initial_preview["feasible"] = (initial_preview["force_n"] <= 200.0
                        and initial_preview["moment_nm"] <= 60.0 and initial_preview["torque_fraction"] <= 1.0)
                    attempt["activation_boundary_execution_preview"] = initial_preview
                    if not initial_preview["feasible"]:
                        raise ValueError("CARTESIAN_BRIDGE_ACTIVATION_PREVIEW_REJECTED")
            attempt["feasible"] = True
            attempts.append(attempt)
            selected = (planned_candidate, schedule, screen, bridge,
                        ((origin_mapped,bridge.endpoint_jumps()) if bridge is not None and coordinate_handoff else None))
            break
        except (ValueError, RuntimeError) as error:
            attempt["feasible"] = False
            attempt["reason"] = f"{type(error).__name__}:{error}"
            attempts.append(attempt)
    return attempts,selected

def preflight(spec,new_contract,reference_q,reference_dq,reference_ddq,target_observation,target_interface,measurement,target_model,runtime,plant,bridge,label):
    attempt={}
    origin_candidate = _candidate(label+"_activation_preview", TaskPhase.RETURN,
        reference_q, reference_dq, spec, WaypointExecutionContext.ACTIVE_RECOVERY)
    origin_mapped = mapped_with_bridge(new_contract.prepare(origin_candidate),
        origin_candidate, reference_q, reference_dq, reference_ddq, bridge, 0.0)
    preview_context = build_stage5_loaded_execution_context(
        plant=plant, measurement=measurement, observation=target_observation,
        interface_state=target_interface, human_model=target_model,
        cuff_allocator=runtime["allocator"], target=origin_mapped.execution_target)
    estimated = target_observation.as_array()
    acceleration = (new_contract.position_gain*(reference_q-estimated[:2])
                    + new_contract.velocity_gain*(reference_dq-estimated[2:]))
    action = target_model.inverse_dynamics(estimated[:2], estimated[2:], acceleration)
    preview = preview_context.preview_command_batch(action[None, :])
    initial_preview = {
        "scope": "current measured activation boundary only; every subsequent interval retains supervisor",
        "force_n": float(np.linalg.norm(preview.force_total_n[0])),
        "moment_nm": float(np.linalg.norm(preview.moment_total_nm[0])),
        "torque_fraction": float(np.max(np.abs(preview.unclipped_joint_torque_nm[0])/plant.torque_limits_nm)),
    }
    initial_preview["feasible"] = (initial_preview["force_n"] <= 200.0
        and initial_preview["moment_nm"] <= 60.0 and initial_preview["torque_fraction"] <= 1.0)
    attempt["activation_boundary_execution_preview"] = initial_preview
    if not initial_preview["feasible"]:
        raise ValueError("CARTESIAN_BRIDGE_ACTIVATION_PREVIEW_REJECTED")
    return initial_preview

def measured(origin_mapped,spec,new_contract,reference_q,reference_dq,reference_ddq,target_observation,target_interface,measurement,target_model,runtime,plant,bridge,label):
    attempt={}
    preview_context = build_stage5_loaded_execution_context(
        plant=plant, measurement=measurement, observation=target_observation,
        interface_state=target_interface, human_model=target_model,
        cuff_allocator=runtime["allocator"], target=origin_mapped.execution_target)
    estimated = target_observation.as_array()
    acceleration = (new_contract.position_gain*(reference_q-estimated[:2])
                    + new_contract.velocity_gain*(reference_dq-estimated[2:]))
    action = target_model.inverse_dynamics(estimated[:2], estimated[2:], acceleration)
    preview = preview_context.preview_command_batch(action[None, :])
    initial_preview = {
        "scope": "current measured activation boundary only; every subsequent interval retains supervisor",
        "force_n": float(np.linalg.norm(preview.force_total_n[0])),
        "moment_nm": float(np.linalg.norm(preview.moment_total_nm[0])),
        "torque_fraction": float(np.max(np.abs(preview.unclipped_joint_torque_nm[0])/plant.torque_limits_nm)),
    }
    initial_preview["feasible"] = (initial_preview["force_n"] <= 200.0
        and initial_preview["moment_nm"] <= 60.0 and initial_preview["torque_fraction"] <= 1.0)
    attempt["activation_boundary_execution_preview"] = initial_preview
    if not initial_preview["feasible"]:
        raise ValueError("CARTESIAN_BRIDGE_ACTIVATION_PREVIEW_REJECTED")
    return initial_preview

def solve_prefix(z,plant):
    t=z['token'];u=z['prefix']
    if t['stage']=='COMMISSIONING':
        require(t['source']==u['observation'].sample_timestamp_s and t['type']==u['segment'],'COMMISSION_SOURCE')
        return commission(**u)
    plant.neutral_robot_q=z['neutral'].copy()
    require(t['stage']=='ACTIVE_RECOVERY' and t['source']==u['target_observation'].sample_timestamp_s
          and t['source']==u['measurement'].sample_time_s and t['type']==u['phase']
          and t['belief']==u['belief'].sequence==lab.belief.sequence,('RECOVERY_SOURCE',t,u['target_observation'].sample_timestamp_s,u['measurement'].sample_time_s))
    require(t['geometry']==key(u['clearance']),'RECOVERY_GEOMETRY')
    require(t['robot']==describe(plant).hex(),('RECOVERY_ROBOT',t['robot'],describe(plant).hex()))
    if t.get('select_terminal'):
        # Consume only the initial fitted observation and its exact reference
        # origin. The clearance object is the request copy. No future sensing.
        require(u['count']==0 and u['phase']=='CAPTURE' and not u['model_activated'],'TERMINAL_SOURCE')
        sel=terminal(spec=u['spec'],goal=np.asarray(u['spec'].start_return_target_rad),clearance=u['clearance'],origin=u['reference_q'])
        require(sel['feasible'],'ACTIVE_RECOVERY_TERMINAL_REFERENCE_SEARCH_NO_FEASIBLE_POINT_FOUND')
        u['recovery_reference_target']=np.asarray(sel['reference_target_rad']).copy()
        return (*restore(plant=plant,**u),sel)
    return restore(plant=plant,**u)

def dispatch(b,z):
    if 'static_session' in z:
        from livebind import bind_live
        require(not b.rows and not getattr(b,'support_bound',False),'WORKER_STATIC_ONCE')
        bind_live(z['static_session'],b)
        pr.static()
        # Preload the whole candidate path before confirming static readiness.
        import cd_worker,gc,exact_nonnegative
        require(lab.q0['autonomous_recovery_options']['defer_cyclic_gc'],'GC_CONTRACT')
        gc.collect()
        gc.disable()  # finite process, all pools already retained for the exit audit
        b.support_bound=True
        return dict(confirmed_key=lab.key,mapper=pr.mapper_id)
    if 'prefix' not in z:
        from cd_worker import solve
        return solve(b,z,planned)
    if z['token'].get('select_terminal'):
        from livebind import bind_live
        bind_live(z['prefix']['belief'],b)
        assert pr.lab.key==z['live_key'], (pr.lab.key,z['live_key'])
    ref=Q.sample
    def fast(s,t):return exactjet(s,t,ref)
    with patch.object(Q,'sample',fast):
        ans=solve_prefix(z,worker_plant)
    if z['token'].get('select_terminal'):
        from livebind import target
        target(np.array(ans[-1]['reference_target_rad']))
        pr.static()
    return dict(result=ans)

class PrefixJob:
    def __init__(self,holder,stage,context,delay):
        p=holder.proc;self.owner=holder
        require(p.pending is None and delay>=1 and delay<19,'PREFIX_PENDING')
        self.life=l=context['lifecycle']
        self.d=context['runtime'];self.delay=delay
        t=context['observation'].sample_timestamp_s
        self.req=q=l.request(stage,t,asynchronous=True)
        self.v=l.source_versions[q.request_id]
        self.w=self.d['wall_session'];self.i=self.w.steps
        require(self.w.source_ns(t)==q.sensor_capture_ns and self.i%20==0,'PREFIX_TIMESTAMP')
        self.token=token=dict(prefix=True,stage=stage,idx=q.request_id,source=t,capture=q.sensor_capture_ns,
                              epoch=self.w.epoch_ns,step=self.i,delay=delay)
        if stage=='COMMISSIONING':
            k=pick(C_KEYS,context)
            k['runtime']={'model':Box(geometry=self.d['model'].geometry)}
            token.update(type=k['segment'])
            self.origin=seal((k['commissioning_waypoints'],k['envelope'],k['runtime']['model'].geometry))
        else:
            k=pick(R_KEYS,context)
            k['runtime']={'allocator':self.d['allocator']}
            k['count']=len(context['result']['segments'])
            token.update(type=k['phase'],geometry=key(k['clearance']),robot=describe(context['plant']).hex(),
                         belief=k['belief'].sequence)
            self.origin=proof_input(context)
            if getattr(holder,'worker_selection',False) and k['count']==0:
                token.update(select_terminal=True)
        frame=dict(token=token,prefix=k)
        if token.get('select_terminal'):frame['live_key']=lab.key
        if stage=='ACTIVE_RECOVERY':
            frame['neutral']=context['plant'].neutral_robot_q
        self.sent=now();p.pending=self
        l.mark(q,'enqueue_ns',self.sent)
        self.sha,self.size=p.link.submit(frame)
        self.done=now()
        self.hold=holder.check
        if self.hold:self.raw=pickle.dumps(frame,5)
    def collect(self,d):
        link=self.owner.proc.link;l=self.life;q=self.req;t=self.token
        require(self.w.steps-self.i==20*self.delay and self.w.epoch_ns==t['epoch'] and self.w.active
              and self.owner.proc.pending is self and self.w is d['runtime']['wall_session']
              and l.version_provider().episode_epoch==self.v.episode_epoch and l._outstanding is q
              and not self.w.limit_violations and not self.d.get('stage1g_owner_revoked'),'PREFIX_JOB_CONTEXT')
        if t['stage']=='COMMISSIONING':
            require(t['type']==d['segment'] and self.origin==seal((d['commissioning_waypoints'],d['envelope'],
                    self.d['model'].geometry)),'COMMISSION_CHANGED')
        else:
            require(t['type']==d['phase'] and self.origin==proof_input(d) and key(d['clearance'])==t['geometry']
                    and describe(d['plant']).hex()==t['robot'],'RECOVERY_CHANGED')
        moment=now()
        a=link.try_recv()
        if a is None:
            if self.owner.pace:self.owner.reject('PREFIX_WORKER_LATE')
            if not select.select([link.sock],[],[],3)[0]:raise RuntimeError('PREFIX_NO_REPLY')
            a=link.try_recv()
        require(a is not None and a['token']==t and a['pid']==link.pid and a['input_sha']==self.sha,'PREFIX_RECEIPT')
        if 'error' in a:raise RuntimeError(a['stack'])
        ws=a['start'][0];we=a['finish'][0]
        require(q.sensor_capture_ns<=self.sent<=ws<=we<=a['collected']<=a['decoded'],'PREFIX_IPC_CLOCK')
        l.mark(q,'worker_start_ns',ws);l.mark(q,'compute_finish_ns',we)
        l.receipt_versions[q.request_id]=l.version_provider()
        l.mark_once(q,'scientific_receipt_ns')
        require(not l.expired(q),'PREFIX_AGE')
        self.owner.proc.pending=None
        rec=dict(**t,pid=link.pid,source_step=self.i,current_step=self.w.steps,
            enqueued=self.sent,sent=self.done,request_bytes=self.size,response_bytes=a['size'],
            ws=ws,we=we,first_poll=moment,received=a['collected'],decoded=a['decoded'],input_sha=self.sha,output_sha=a['output_sha'])
        self.owner.jobs.append(rec)
        if self.hold:
            o=solve_prefix(pickle.loads(self.raw),self.owner.oracle)
            require(pr.compatible(o,a['result']),'PREFIX_DIFFERENCE')
            rec['equivalent']=True
        return a['result'],(we-ws)*1e-6
