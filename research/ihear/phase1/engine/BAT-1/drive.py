"""BAT-1 adaptation of R2-N.3 Scientific light_drive, only registered nominal."""
from telemetry import Gate, initial, ns
from bridge import BAT, jet, clean
import bootstrap
from pathlib import Path
from dataclasses import replace
import json,time
import numpy as np
from phase_coordinates import Phase,Limits
from native_integration import model_key
from r1_motion import measured_residual
from time_adapter import from_scheduler,NewTaskClock,commit_return,reference_transition,stopping_task_state
from resource_execution import ResourceExecution
from traction_mpc_stage5.full3d_adaptive_integration_v1 import runtime as rt
from native_reference_owner import NativeReferenceOwner
from traction_mpc_stage5.task import TaskPhase,at_goal
from profiling import data
from normal_reference import fork_values, normal_schedule
from light_policy import components
from physical_candidate import inspect_candidate

def normal_endpoint_ready(owner, now, receipt, spec, goal, rest_authorized):
    schedule = owner.schedule
    if not rest_authorized or schedule is None or owner.elapsed(now) < schedule.duration_s-1e-12:
        return False
    end = schedule.sample(schedule.duration_s)
    return bool(receipt and receipt.get('applied') and receipt.get('supervisor_mode') == 'TRACK'
                and receipt.get('native_steps') == 20
                and receipt.get('stage1g_reference_schedule_digest') == schedule.digest
                and np.array_equal(receipt.get('q_ref_rad'), end.q_rad)
                and np.array_equal(receipt.get('dq_ref_rad_s'), end.dq_rad_s)
                and np.array_equal(receipt.get('stage1g_reference_acceleration_rad_s2'), end.ddq_rad_s2)
                and np.all(end.dq_rad_s == 0) and np.all(end.ddq_rad_s2 == 0)
                and rt.in_original_terminal_box(spec, end.q_rad, goal))


def run(loc,out,policy,args):
    canary_stop_after_s=args.stop
    out=Path(out);runtime=loc['runtime'];plant=runtime['plant'];wall=runtime['wall_session'];life=runtime['plan_lifecycle'];spec=loc['spec'];b=loc['updater'].snapshot();sch=from_scheduler(loc['scheduler']);config=loc['config'];clearance=loc['clearance'];opts=runtime['autonomous_recovery_options']
    if not wall.scientific or args.async_owner: raise RuntimeError('SCIENTIFIC_ONLY')
    from light_transaction import LocalTx
    from light_packet import Denied,DT,H
    from profiling import install,meter,report
    from concurrent.futures import ThreadPoolExecutor
    install(runtime)
    from profiling import wrapped
    from light_transaction import LocalTx
    LocalTx._execute=wrapped(LocalTx._execute,'native_execution')
    arm=loc.get('qualification_arm')
    if arm != 'commissioning_only':raise RuntimeError('IDENTIFIER_MODE_CHANGED')
    offers=None
    epoch=float(plant.data.time);task_start=epoch;task_start_steps=wall.steps;task_state=loc['task_state'];last_time=epoch;ref=loc['reference_state'];acc=loc['reference_acceleration']
    owner=NativeReferenceOwner((ref[:2],ref[2:],acc),runtime=runtime,epoch_s=epoch);tx=LocalTx(runtime,owner,sch,b);resource=ResourceExecution(epoch)
    runtime['stage1g_transaction']=tx;runtime['stage1g_phase']=task_state.phase
    guard = Gate(loc,tx)
    clock=NewTaskClock(projected_dwell=runtime['sensor_task_clock'].projected_dwell);runtime['sensor_task_clock']=clock
    lim=Limits(np.asarray(spec.task_joint_velocity_limit_rad_s)*sch.reference_velocity_fraction,np.asarray(spec.task_joint_acceleration_limit_rad_s2)*sch.reference_acceleration_fraction,np.c_[b.human_model().q_min_rad,b.human_model().q_max_rad])
    coordinates=Phase(ref[:2],spec.outbound_goal_target_rad);next_decision=epoch;terminal=False;trace=[];decisions=[];events=[];last_receipt=None;status='RUNNING';reason=None;start_wall=time.monotonic()
    deferred={}
    def dump(n,x):
        if not wall.scientific and wall.active and n in ('D_HANDOFF.json','D_PROGRESS.json','D_EXCEPTION.json'):
            deferred[n]=rt._jsonable(x)
            return
        (out/n).write_text(json.dumps(rt._jsonable(x),indent=2,allow_nan=False))
    def build(x,epoch_s):
        if (observation.sample_timestamp_s != measurement.sample_time_s
                or split.sample_timestamp_s != measurement.sample_time_s
                or not split.human_motion_valid or observation.human_model_version != f'belief_{b.sequence}'):
            raise Denied('M0_SOURCE_OR_MODEL_MISMATCH')
        residual,_=measured_residual(runtime['model'],observation,interface,split.human_motion_acceleration_rad_s2)
        return dict(x=x,observed=(state[:2].copy(),state[2:].copy(),split.human_motion_acceleration_rad_s2.copy()),wrench=np.r_[interface.measured_force_world_n,interface.measured_moment_world_nm],phase=coordinates,limits=lim,task_phase=phase,belief=b,scheduler=sch,residual=residual,offset=offset.copy(),epoch_s=epoch_s,source=float(measurement.sample_time_s),task_elapsed=epoch_s-task_start)
    dump('D_HANDOFF.json',dict(epoch=epoch,reference=ref,acceleration=acc,phase=task_state.phase.value,belief_sequence=b.sequence,beta=b.beta,mode=arm,all_limits=vars(spec),resource_limit_s=30.,canary_stop_after_s=canary_stop_after_s))
    bat=BAT(MODE,lim,spec,sch,b,coordinates)
    mj,identity=initial(plant)
    np.save(out/'handoff.npy',mj)
    dump('identity.json',dict(state=identity,key=str(model_key(b,sch.clearance_evaluator)),dt=wall.dt,start_step=wall.steps,
        start_receipt=guard.first_receipt,torque=plant.torque_limits_nm,robot_rom=plant.model.jnt_range[plant.robot_joint_ids],
        robot_v=rt.CR12_VELOCITY_LIMITS_RAD_S,rom=guard.rom,force=config['cuff_force_limit_n'],moment=config['cuff_moment_limit_nm']))
    if MODE=='B' and not np.array_equal(np.load(out.parent/'A/handoff.npy'),mj): raise Denied('PHYSICAL_START_MISMATCH')
    start_wall=time.monotonic()
    try:
        tick=None
        packet = None
        kind = None
        guard.physical()
        while True:
            if tick is not None:tick.__exit__(None,None,None)
            guard.begin()
            tick=meter('owner_other');tick.__enter__()
            with meter('sensor_capture'):truth,measurement=rt._capture_boundary(runtime)
            now=float(plant.data.time)
            # Identical commissioning_only identifier semantics: no beta or
            # identifier residual-weight updates during TASK. Measurement-only
            # objective residual is separately logged on each decision.
            current_b=loc['updater'].snapshot()
            if model_key(current_b,sch.clearance_evaluator)!=model_key(b,sch.clearance_evaluator):raise RuntimeError('UNEXPECTED_COMMISSIONING_ONLY_MODEL_CHANGE')
            runtime['model']=b.human_model();runtime['model_sequence']=b.sequence;runtime['contract'].human_model=runtime['model'];sch.human_model=runtime['model']
            try:
                observation,interface=runtime['observer'].update(measurement,runtime['model'],human_model_version=f'belief_{b.sequence}')
                state=observation.as_array()
            except (ValueError, RuntimeError) as err:
                guard.fail('HUMAN_OBSERVATION_UNAVAILABLE:'+str(err))
                raise
            if offers is not None and resource.mode=='RUNNING':
                with meter('identifier_fit'):offers.observe(loc,observation,interface,runtime['model'])
            split=runtime['monitor'].update(sample_timestamp_s=observation.sample_timestamp_s,estimated_dq_rad_s=state[2:],cuff_force_world_n=interface.measured_force_world_n,cuff_moment_world_nm=interface.measured_moment_world_nm,interface_translation_human_m=interface.displacement_human_m,interface_velocity_human_m_s=interface.velocity_human_m_s,interface_rotation_human_rad=interface.rotation_error_human_rad,interface_angular_velocity_human_rad_s=interface.angular_velocity_human_rad_s,command_wrench_world=runtime['last_command'].wrench_total_world,robot_joint_torque_command_nm=runtime['last_command'].joint_torque_command_nm)
            authority=runtime['authority'].evaluate(split);hard=authority.abort_reason if authority.violation else None
            if hard is None and np.linalg.norm(interface.measured_force_world_n)>float(config['cuff_force_limit_n'])+1e-9:hard='REALIZED_CUFF_FORCE_LIMIT'
            if hard is None and np.linalg.norm(interface.measured_moment_world_nm)>float(config['cuff_moment_limit_nm'])+1e-9:hard='REALIZED_CUFF_MOMENT_LIMIT'
            if hard is None and np.any(np.abs(measurement.robot_dq_rad_s)>rt.CR12_VELOCITY_LIMITS_RAD_S+1e-9):hard='CR12_VELOCITY_LIMIT'
            if hard is None and clearance.evaluate(state[:2])< -1e-9:hard='SESSION_CLEARANCE_LIMIT'
            violation=rt.task_limit_violation(spec,state[:2],state[2:],split.human_motion_acceleration_rad_s2,acceleration_authority_valid=split.human_motion_valid)
            hard=hard or violation
            x=owner.sample(now);dt=max(0.,now-last_time);last_time=now
            row=dict(time_s=now,task_elapsed_s=now-task_start,phase=task_state.phase.value,reference_q_rad=x.q_rad,reference_dq_rad_s=x.dq_rad_s,reference_ddq_rad_s2=x.ddq_rad_s2,estimated_state=state,measured_force_n=interface.measured_force_world_n,measured_moment_nm=interface.measured_moment_world_nm,observed_acceleration_rad_s2=split.human_motion_acceleration_rad_s2,FAST_valid=split.fast_motion_valid,Human20ms_valid=split.human_motion_valid,safety_reason=hard,clearance_m=float(clearance.evaluate(state[:2])),sleeve_gap_m=float(clearance.envelope.measured_sleeve_gap(interface.human_position_world_m,interface.human_rotation_world)),evaluation_only_human_state=np.r_[truth.human_q_rad,truth.human_dq_rad_s],evaluation_only_contact=rt._active_contact_pairs(plant),robot_q_rad=measurement.robot_q_rad,robot_dq_rad_s=measurement.robot_dq_rad_s,resource_mode=resource.mode)
            row['host_ns']=time.monotonic_ns();trace.append(row)
            row['source_s']=float(observation.sample_timestamp_s)
            if not split.human_motion_valid or not np.isfinite(state).all():
                guard.fail('HUMAN_OBSERVATION_INVALID')
            if hard:
                guard.fail(hard)
            if now-task_start >= 30. - 1e-10:
                guard.fail('TASK_TIME_BUDGET')
            if args.ticks is not None and wall.steps-task_start_steps == args.ticks*wall.sensor_steps:
                status='PREFIX_COMPLETE'
                break
            phase_changed=False
            if resource.mode=='RUNNING':
                previous=task_state;goal=np.asarray(spec.start_return_target_rad if previous.phase is TaskPhase.RETURN else spec.outbound_goal_target_rad)
                complete_ref=normal_endpoint_ready(owner, now, last_receipt, spec, goal,
                                                   terminal or previous.phase is TaskPhase.HOLD)
                row['endpoint_receipt_ok']=complete_ref
                proposed=clock.transition(spec,previous,state[:2],state[2:],dt,ddq_rad_s2=split.human_motion_acceleration_rad_s2,acceleration_authority_valid=split.human_motion_valid,abort_reason=None,sample_time_s=observation.sample_timestamp_s,physical_time_s=now,captured_samples=wall.sampled_estimates[-max(2,int(dt/.005)+3):])
                if previous.phase is TaskPhase.RETURN and proposed.phase is TaskPhase.COMPLETE:
                    source=float(observation.sample_timestamp_s);projection=rt.causal_return_projection(spec,state,split.fast_motion_acceleration_rad_s2,split.human_motion_acceleration_rad_s2,fast_valid=split.fast_motion_valid,slow_valid=split.human_motion_valid,aligned=abs(split.sample_timestamp_s-source)<=1e-12,source_age_s=now-source,horizon_s=.010)
                    projection.update(source_sample_time_s=source,source_capture_ns=wall.source_ns(source),reference_ready=complete_ref,belief_sequence=b.sequence,observation_model_version=observation.human_model_version)
                    runtime.setdefault('return_projection_guards',[]).append(projection);complete_ref=complete_ref and projection['ready']
                task_state=reference_transition(spec,previous,proposed,dt,complete_ref,continuous_hold=bool(opts.get('robust_hold_reference',False)))
                row['clock_state']=str(task_state)
                if task_state.phase is TaskPhase.ABORTED:status='SAFETY_FAILURE';reason=task_state.abort_reason;break
                if task_state.phase is TaskPhase.COMPLETE:
                    record=commit_return(wall,runtime['return_projection_guards'][-1],phase_elapsed_at_boundary_s=previous.phase_elapsed_s+dt,boundary_physics_s=now,phase_timeout_s=spec.phase_timeout_s,task_start_s=task_start,task_timeout_s=30.,inspect_sample=None)
                    if record['action']=='COMPLETE':status='COMPLETE';runtime['return_projection_finalization']=record;break
                    if record['action']=='ABORT':status='SAFETY_FAILURE';reason=record['reason'];break
                    task_state=replace(previous,phase_elapsed_s=previous.phase_elapsed_s+dt)
                if task_state.phase is not previous.phase:
                    phase_changed=True
                    events.append(dict(event='PHASE_CHANGE',old=previous.phase.value,new=task_state.phase.value,time_s=now));runtime['task_phase_version']=runtime.get('task_phase_version',0)+1;runtime['stage1g_phase']=task_state.phase
                    terminal=False;next_decision=now
                    if task_state.phase is TaskPhase.RETURN:coordinates=Phase(x.q_rad,spec.start_return_target_rad)
                runtime['stage1g_phase']=task_state.phase
            phase=task_state.phase;key=model_key(b,sch.clearance_evaluator);offset=state[:2]-x.q_rad
            ctx=dict(epoch=now,observation=observation,interface=interface,measurement=measurement,phase=phase,expected_key=key)
            av=split.human_motion_acceleration_rad_s2;valid=split.human_motion_valid
            guard.current = observation, interface, measurement
            due = packet is None or phase_changed or owner.elapsed(now) >= H-1e-12
            row['service_phase']=phase.value
            if due:
                begin=ns()
                rest=phase is TaskPhase.HOLD or (not phase_changed and packet is not None
                    and owner.elapsed(now)>=owner.schedule.duration_s)
                req = life.request('STAGE1G_BAT1_REST' if rest else 'STAGE1G_BAT1_REVIEW',
                                   measurement.sample_time_s, asynchronous=False)
                record=dict(phase=phase.value,time_s=now,source_s=measurement.sample_time_s,
                            request_id=req.request_id,review_start_ns=begin,normal_plan_applied=False,
                            selected=None,normal_rest=rest)
                decisions.append(record)
                def solve():
                    kw = build(x, now)
                    if not rest:
                        return bat.review(owner,kw,record)
                    if np.any(x.dq_rad_s) or np.any(x.ddq_rad_s2) or not rt.in_original_terminal_box(spec,x.q_rad,goal):
                        raise Denied('invalid stationary renewal')
                    path = normal_schedule(fork_values(x), (0,0),
                        rt._candidate('BAT_stationary',phase,x.q_rad,np.zeros(2),spec))
                    sign = coordinates.sign
                    values = components(np.zeros((1,2)), x=x, sign=sign, hard_accel=lim.acceleration,
                        span=np.abs(np.asarray(spec.outbound_goal_target_rad)-spec.start_return_target_rad),
                        model=runtime['model'], residual=kw['residual'], arm=policy.arm)
                    pkt, detail = inspect_candidate(path,sch,b,lim,sign,kw['source'],values[-1][0],values[1][0])
                    record.update(detail,mode='STATIONARY',selected='rest',plan_call=False,
                        origin=bat.active['origin'],origin_host_ns=bat.active['origin_host_ns'],
                        origin_digest=bat.active['origin_digest'],age_s=now-bat.active['origin'],
                        duration_s=path.duration_s,motion_window_s=0.)
                    return pkt, record
                try:
                    with meter('normal_plan'):
                        choice, result_row = life.compute(req,solve)
                    assert record is result_row
                    schedule=choice.normal
                    end=schedule.sample(min(H,schedule.duration_s))
                    record.update(end_q=end.q_rad,end_v=end.dq_rad_s,end_a=end.ddq_rad_s2,
                                  digest=schedule.digest,join=np.max(abs(jet(x)-jet(schedule.sample(0))),axis=1))
                    guard.proposal=record
                    guard.t['take_ns']=record['review_end_ns']=ns()
                    guard.t['review_ms']=(record['review_end_ns']-begin)*1e-6
                    result,last_receipt=tx.write(schedule,choice,req,ctx,av,valid,task_state.phase_elapsed_s,normal=True)
                except Exception as err:
                    tx._finish_failed(req,err)
                    raise
                packet=choice
                record.update(normal_plan_applied=True,receipt=last_receipt['receipt_index'],digest=packet.normal.digest)
                if record['normal_rest'] and not terminal:
                    events.append(dict(event='NORMAL_REST_REFERENCE_COMMIT',time_s=now,phase=phase.value))
                terminal=record['normal_rest'] or schedule.duration_s<=H
                kind=record['mode']
            else:
                result,last_receipt=tx.follow(ctx,packet)
            row['control_kind']=kind
            command,execution=result;row.update(receipt_index=last_receipt['receipt_index'],native_steps=last_receipt['native_steps'],applied_torque_nm=last_receipt['command_torque_nm'],native_mode=last_receipt['supervisor_mode'],generalized_action_nm=execution['generalized_action_nm'],selected_force_n=command.force_total_n,selected_moment_nm=command.moment_total_nm)
            row.update(safety_filter=execution.get('safety_filter'),verified=runtime.get('last_action_executable_verified'))
            if len(trace)%400==0:
                print('D_PROGRESS',round(now-task_start,3),phase.value,'decisions',len(decisions),'ref_deg',np.degrees(x.q_rad),'resource',resource.mode,flush=True)

    except Exception as error:
        import traceback
        status='FAIL'
        reason=str(error)
        dump('D_EXCEPTION.json',dict(reason=reason,traceback=traceback.format_exc()))
    finally:
        if status not in ('COMPLETE','PREFIX_COMPLETE'):
            tx.revoked=True
            runtime['stage1g_owner_revoked']=reason or status
        task_wall=time.monotonic()-start_wall
        dump('service.json',guard.timings)
        dump('return_checks.json',runtime.get('return_projection_guards',[]))
        dump('profile.json',{k[1]:v for k,v in data.items()})
        dump('authority.json',dict(revoked=tx.revoked, reason=runtime.get('stage1g_owner_revoked'),
            end_time=plant.data.time, active_receipt=wall.active_receipt_index,
            last_attempt=runtime.get('last_execution_attempt'), warnings=plant.warning_counts(),
            limit_violations=wall.limit_violations))
        dump('fast.json',guard.fast)
        dump('receipts.json',wall.applied_commands[guard.first_receipt:])
        np.savez_compressed(out/'physical.npz',samples=np.array(guard.native),
            parts=np.array(guard.parts),columns='time,receipt,gaps[5],torque[6],robot_q[6],robot_v[6],human_q[2],human_v[2],human_a[2],wrench[6]')
        if tick is not None:tick.__exit__(None,None,None)
        dump('exclusive.json',report())
        if offers is not None:dump('model_offers.json',offers.records)
        life.fail_pending(reason or status)
        # Same scientific epoch end as native abort/completion; no implicit
        # host-time catch-up or extra physics after a terminal boundary.
        if wall.active:wall.end_ns=wall.clock();wall.active=False
        for n,record in deferred.items():dump(n,record)
        dump('D_TRACE.json',trace);dump('D_DECISIONS.json',clean(decisions));dump('D_EVENTS.json',events);dump('D_RESOURCE.json',vars(resource));dump('D_NATIVE_OWNERSHIP.json',tx.journal)
        result=dict(status=status,reason=reason,evidence=runtime.get('stage1g_evidence','ORIGINAL_MODEL_LIVE'),task_elapsed_s=float(plant.data.time)-task_start,task_native_steps=wall.steps-task_start_steps,total_session_native_steps=wall.steps,total_clock_s=float(plant.data.time),wall_s=task_wall,phase=task_state.phase.value,hold_completed=task_state.outbound_hold_completed,decisions=len(decisions),accepted_optimized_decisions=sum(d['selected']=='new' and bool(d.get('normal_plan_applied',False)) for d in decisions),observations=len(trace),model_updates_TASK=sum(r['outcome']=='ACTIVATED' for r in offers.records) if offers else 0,identifier_residual_updates_TASK=sum(r['outcome']=='ACTIVATED' for r in offers.records) if offers else 0,measurement_residual_evaluations=len(decisions),resource=vars(resource),terminal_events=[e for e in events if e['event']=='NORMAL_REST_REFERENCE_COMMIT'],last_observed_state=None if not trace else trace[-1]['estimated_state'])
        dump('D_RESULT.json',result)
        if status!='COMPLETE':
            dump('failure.json',dict(status=status,reason=reason,clock=plant.data.time,
                step=wall.steps,first_guard=guard.failure,trace=trace[-1:] or None,physical=guard.native[-1:],
                review=clean(decisions[-1:]),last_fast=guard.fast[-1:],receipt=wall.applied_commands[-1:]))
        bat.archive(out)
        policy.record=clean(decisions)
    return result
