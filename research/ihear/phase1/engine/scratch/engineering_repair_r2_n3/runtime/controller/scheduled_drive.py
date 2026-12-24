"""Isolated D driver; requires outer eight-gate admission before any live call."""
import bootstrap
from pathlib import Path
from dataclasses import replace
from fractions import Fraction as F
import json,time
import numpy as np
from phase_coordinates import Phase,State,Limits
from reference_kernel import Plan,Piece
from exact_runtime_reference import ExactSchedule
from native_integration import model_key
from event_coverage import prepare_events,certificate
from native_moving_transaction import MovingTransaction
from joint_decision import optimize,measured_residual
from time_adapter import from_scheduler,NewTaskClock,commit_return,reference_transition,stopping_task_state
from resource_execution import ResourceExecution
from traction_mpc_stage5.full3d_adaptive_integration_v1 import runtime as rt
from native_reference_owner import NativeReferenceOwner
from traction_mpc_stage5.task import TaskPhase,at_goal

def stationary(q,phase,spec,duration=.100):
    candidate=rt._candidate('stage1g_stationary_reference',phase,np.asarray(q),np.zeros(2),spec)
    return ExactSchedule(Plan((Piece(duration,tuple((F(float(x)),) for x in q)),)),Phase(np.zeros(2),np.ones(2)),candidate)

def remaining(owner,now,phase,spec):
    s=owner.schedule
    if s is None:return None
    elapsed=owner.elapsed(now)
    if elapsed>=s.duration_s:return stationary(owner.sample(now).q_rad,phase,spec)
    return s.suffix(elapsed)

def run(loc,out,policy,args):
    entered_ns=time.monotonic_ns()
    canary_stop_after_s=args.stop
    out=Path(out);runtime=loc['runtime'];plant=runtime['plant'];wall=runtime['wall_session'];life=runtime['plan_lifecycle'];spec=loc['spec'];b=loc['updater'].snapshot();sch=from_scheduler(loc['scheduler']);config=loc['config'];clearance=loc['clearance'];opts=runtime['autonomous_recovery_options']
    if not wall.scientific and not args.async_owner:raise RuntimeError('HOST_REQUIRES_ASYNC_OWNER')
    from scheduled42 import ScheduledTx,grid,reference,sample_next,loaded
    from light_transaction import LocalOffers as Offers
    from light_packet import certify,jerk_piece,schedule,Denied,DT,H
    from profiling import install,meter,report
    from concurrent.futures import ThreadPoolExecutor
    install(runtime)
    from profiling import wrapped
    from light_transaction import LocalTx
    LocalTx._execute=wrapped(LocalTx._execute,'native_execution')
    arm=loc.get('qualification_arm')
    if arm not in ('commissioning_only','continual_adaptive'):raise RuntimeError('IDENTIFIER_MODE_CHANGED')
    offers=Offers(float(plant.data.time)) if arm=='continual_adaptive' else None
    epoch=float(plant.data.time);task_start=epoch;task_start_steps=wall.steps;task_state=loc['task_state'];last_time=epoch;ref=loc['reference_state'];acc=loc['reference_acceleration']
    owner=NativeReferenceOwner((ref[:2],ref[2:],acc),runtime=runtime,epoch_s=epoch);tx=ScheduledTx(runtime,owner,sch,b);resource=ResourceExecution(epoch)
    runtime['stage1g_transaction']=tx;runtime['stage1g_phase']=task_state.phase
    clock=NewTaskClock(projected_dwell=runtime['sensor_task_clock'].projected_dwell);runtime['sensor_task_clock']=clock
    lim=Limits(np.asarray(spec.task_joint_velocity_limit_rad_s)*sch.reference_velocity_fraction,np.asarray(spec.task_joint_acceleration_limit_rad_s2)*sch.reference_acceleration_fraction,np.c_[b.human_model().q_min_rad,b.human_model().q_max_rad])
    coordinates=Phase(ref[:2],spec.outbound_goal_target_rad);next_decision=epoch;terminal=False;trace=[];decisions=[];events=[];last_receipt=None;status='RUNNING';reason=None;start_wall=time.monotonic()
    from scheduled42 import sampled_boundary
    wall.boundary=lambda:sampled_boundary(wall)
    registered_key=model_key(b,sch.clearance_evaluator)
    fixed_model=b.human_model()
    from owner_cache42 import install as observed_once
    observation_for=observed_once(runtime,fixed_model)
    map_args=__import__('pickle').dumps((spec,runtime['contract'].cuff_allocator),protocol=5)
    deferred={}
    def dump(n,x):
        if not wall.scientific and wall.active and n in ('D_HANDOFF.json','D_PROGRESS.json','D_EXCEPTION.json'):
            deferred[n]=rt._jsonable(x)
            return
        (out/n).write_text(json.dumps(rt._jsonable(x),indent=2,allow_nan=False))
    pool=bridge if args.async_owner else None
    from threading import Event
    release_worker=Event()
    import os
    separate=bool(os.getenv("PILOT41_PROCESS"))
    def worker(snapshot,delay,deadline):
        if delay:
            with meter('injected_wait'):release_worker.wait()
        if separate:
            from isolated_worker import submit_plan
            return submit_plan(snapshot,deadline)
        return policy(**snapshot)
    pending=None;packet=None;hold_since=None;kind=None
    def issue(stage,source=None):
        req=life.request('STAGE1G_P4_'+stage,measurement.sample_time_s if source is None else source,asynchronous=False);life.compute(req,lambda:None);return req
    def build(x,epoch_s):
        residual,_=measured_residual(runtime['model'],observation,interface,split.human_motion_acceleration_rad_s2)
        import pickle
        return dict(_map_args=map_args,x=x,observed=(state[:2].copy(),state[2:].copy(),split.human_motion_acceleration_rad_s2.copy()),wrench=np.r_[interface.measured_force_world_n,interface.measured_moment_world_nm],phase=coordinates,limits=lim,task_phase=phase,belief=b,scheduler=sch,residual=residual,offset=offset.copy(),epoch_s=epoch_s,source=float(measurement.sample_time_s),task_elapsed=epoch_s-task_start)
    def next_ok(p,x,off,stop):
        dv=abs(state[2:]-x.dq_rad_s)
        reserve=dv*DT+.5*(np.asarray(spec.task_joint_acceleration_limit_rad_s2)+lim.acceleration)*DT**2
        return p.in_band(off-reserve) and p.in_band(off+reserve) and now-task_start+DT+stop.duration_s+.515<30.
    def change_model(bb,ss,oo,uu):
        nonlocal b,sch
        b,sch=bb,ss;loc['updater']=uu;runtime['observer']=oo;runtime['model']=bb.human_model();runtime['model_sequence']=bb.sequence
        runtime['contract'].human_model=runtime['model'];tx.scheduler=ss;tx.belief=bb
    setup_ns=time.monotonic_ns()
    first_service_ns=None
    format_error=None
    dump('D_HANDOFF.json',dict(epoch=epoch,reference=ref,acceleration=acc,phase=task_state.phase.value,belief_sequence=b.sequence,beta=b.beta,mode=arm,all_limits=vars(spec),resource_limit_s=30.,canary_stop_after_s=canary_stop_after_s))
    try:
        tick=None
        seed=None
        start_attempts=0
        tx.activation_identity=loaded(tx)
        if os.getenv("PILOT41_PRESTAGE"):
            sample=wall.sampled_estimates[-1]
            src=sample['sample_time_s']
            xs=owner.sample(epoch)
            if np.any(xs.dq_rad_s) or np.any(xs.ddq_rad_s2):raise Denied('async_seed_requires_rest')
            if str(sample['model_version']) not in (str(b.sequence),f'belief_{b.sequence}'):raise Denied('seed_observation_model')
            init=rt._candidate('P4_startup_hold',task_state.phase,xs.q_rad,np.zeros(2),spec)
            seed=certify(schedule([jerk_piece(xs,np.zeros(2))],init),sch,b,lim,sample['estimated_state'][:2]-xs.q_rad,.001,None,src)
            if os.getenv("PILOT41_PACED"):
                import paced
                wall.catch_up("seed_preparation")
                paced.advance(wall,wall.steps//wall.sensor_steps+1)
                prior=wall.applied_commands[wall.active_receipt_index]
                if not prior.get('apply_ns') or wall.clock()-prior['apply_ns']>40_000_000:
                    raise Denied('NO_FRESH_LOADED_HANDOFF')
        while True:
            if tick is not None:tick.__exit__(None,None,None)
            tick=meter('owner_other');tick.__enter__()
            if first_service_ns is None:first_service_ns=wall.clock()
            sample_next(wall)
            with meter('sensor_capture'):truth,measurement=rt._capture_boundary(runtime)
            now=float(plant.data.time)
            if not wall.scientific and packet is not None and resource.mode=='RUNNING' and not terminal and task_state.phase is not TaskPhase.HOLD:
                steps=grid(wall)-owner.step_segments[-1][0]
                if steps>packet.normal.endpoint_native_steps or steps%wall.sensor_steps:
                    raise RuntimeError('OWNER_OUTSIDE_PREPARED_BRAKE_GRID')
            # Identical commissioning_only identifier semantics: no beta or
            # identifier residual-weight updates during TASK. Measurement-only
            # objective residual is separately logged on each decision.
            current_b=loc['updater'].snapshot()
            if model_key(current_b,sch.clearance_evaluator)!=(registered_key if offers is None else model_key(b,sch.clearance_evaluator)):raise RuntimeError('UNEXPECTED_COMMISSIONING_ONLY_MODEL_CHANGE')
            runtime['model']=fixed_model if offers is None else b.human_model();runtime['model_sequence']=b.sequence;runtime['contract'].human_model=runtime['model'];sch.human_model=runtime['model']
            observation,interface=observation_for(measurement,runtime['model'],f'belief_{b.sequence}') if offers is None else runtime['observer'].update(measurement,runtime['model'],human_model_version=f'belief_{b.sequence}');state=observation.as_array()
            if offers is not None and resource.mode=='RUNNING':
                with meter('identifier_fit'):offers.observe(loc,observation,interface,runtime['model'])
            split=runtime['monitor'].update(sample_timestamp_s=observation.sample_timestamp_s,estimated_dq_rad_s=state[2:],cuff_force_world_n=interface.measured_force_world_n,cuff_moment_world_nm=interface.measured_moment_world_nm,interface_translation_human_m=interface.displacement_human_m,interface_velocity_human_m_s=interface.velocity_human_m_s,interface_rotation_human_rad=interface.rotation_error_human_rad,interface_angular_velocity_human_rad_s=interface.angular_velocity_human_rad_s,command_wrench_world=runtime['last_command'].wrench_total_world,robot_joint_torque_command_nm=runtime['last_command'].joint_torque_command_nm)
            authority=runtime['authority'].evaluate(split);hard=authority.abort_reason if authority.violation else None
            if hard is None and np.linalg.norm(interface.measured_force_world_n)>float(config['cuff_force_limit_n'])+1e-9:hard='REALIZED_CUFF_FORCE_LIMIT'
            if hard is None and np.linalg.norm(interface.measured_moment_world_nm)>float(config['cuff_moment_limit_nm'])+1e-9:hard='REALIZED_CUFF_MOMENT_LIMIT'
            if hard is None and np.any(np.abs(measurement.robot_dq_rad_s)>rt.CR12_VELOCITY_LIMITS_RAD_S+1e-9):hard='CR12_VELOCITY_LIMIT'
            actual_clearance=float(clearance.evaluate(state[:2]))
            if hard is None and actual_clearance< -1e-9:hard='SESSION_CLEARANCE_LIMIT'
            violation=rt.task_limit_violation(spec,state[:2],state[2:],split.human_motion_acceleration_rad_s2,acceleration_authority_valid=split.human_motion_valid)
            hard=hard or violation
            target_step=grid(wall)
            x=owner.sample(now);dt=max(0.,now-last_time);last_time=now
            row=dict(time_s=now,task_elapsed_s=now-task_start,phase=task_state.phase.value,reference_q_rad=x.q_rad,reference_dq_rad_s=x.dq_rad_s,reference_ddq_rad_s2=x.ddq_rad_s2,estimated_state=state,measured_force_n=interface.measured_force_world_n,measured_moment_nm=interface.measured_moment_world_nm,observed_acceleration_rad_s2=split.human_motion_acceleration_rad_s2,FAST_valid=split.fast_motion_valid,Human20ms_valid=split.human_motion_valid,safety_reason=hard,clearance_m=actual_clearance,sleeve_gap_m=float(clearance.envelope.measured_sleeve_gap(interface.human_position_world_m,interface.human_rotation_world)),evaluation_only_human_state=np.r_[truth.human_q_rad,truth.human_dq_rad_s],evaluation_only_contact=rt._active_contact_pairs(plant),robot_q_rad=measurement.robot_q_rad,robot_dq_rad_s=measurement.robot_dq_rad_s,resource_mode=resource.mode)
            row['host_ns']=time.monotonic_ns();trace.append(row)
            if hard:status='SAFETY_FAILURE';reason=hard;break
            if resource.mode=='STOPPING':
                task_state=stopping_task_state(spec,task_state,dt)
                if task_state.phase is TaskPhase.ABORTED:status='TASK_PROTECTION_FAILURE';reason=task_state.abort_reason;break
            if resource.mode=='STOPPING' and now>=resource.stop_epoch_s+resource.stop_duration_s+.005-1e-10:
                if owner.schedule.digest!=resource.stop_digest or not last_receipt.get('applied') or last_receipt['native_steps']!=wall.sensor_steps:raise RuntimeError('STOP_RECEIPT')
                slow=np.all(abs(state[2:])<=np.asarray(spec.joint_velocity_completion_tolerance_rad_s))
                hold_since=(now if hold_since is None else hold_since) if slow else None
                if hold_since is not None and now-hold_since>=.50-1e-10:
                    resource.mode='LOADED_HOLD_OBSERVED';status='CENSORED_LOADED_STOP';reason=resource.events[0]['reason'];break
            if now-task_start>=30.+1e-10:status='RESOURCE_STOP_INCOMPLETE';reason='BUDGET_EXHAUSTED_WITHOUT_EXECUTED_STOP';break
            phase_changed=False
            if resource.mode=='RUNNING':
                previous=task_state;goal=np.asarray(spec.start_return_target_rad if previous.phase is TaskPhase.RETURN else spec.outbound_goal_target_rad)
                endpoint=None if owner.schedule is None else owner.schedule.sample(owner.schedule.duration_s)
                endpoint_receipt=bool(last_receipt is not None and last_receipt.get('applied') and last_receipt.get('supervisor_mode')=='TRACK' and last_receipt.get('native_steps',0)>0 and endpoint is not None and np.array_equal(last_receipt.get('q_ref_rad'),endpoint.q_rad) and np.array_equal(last_receipt.get('dq_ref_rad_s'),endpoint.dq_rad_s) and np.array_equal(last_receipt.get('stage1g_reference_acceleration_rad_s2'),endpoint.ddq_rad_s2))
                if endpoint_receipt:
                    dwell_steps=0
                    for rr in reversed(wall.applied_commands):
                        if not rr.get('applied'):continue
                        if (rr.get('supervisor_mode')!='TRACK' or rr.get('stage1g_reference_schedule_digest')!=owner.schedule.digest
                            or not np.array_equal(rr.get('q_ref_rad'),endpoint.q_rad) or not np.array_equal(rr.get('dq_ref_rad_s'),endpoint.dq_rad_s)
                            or not np.array_equal(rr.get('stage1g_reference_acceleration_rad_s2'),endpoint.ddq_rad_s2)):break
                        dwell_steps+=rr['native_steps']
                        if dwell_steps>=20:break
                    endpoint_receipt=dwell_steps>=20
                complete_ref=bool(owner.schedule is not None and endpoint_receipt and owner.elapsed(now)>=owner.schedule.duration_s-1e-12 and rt.in_original_terminal_box(spec,x.q_rad,goal) and np.allclose(x.dq_rad_s,0.,atol=1e-10,rtol=0) and np.allclose(x.ddq_rad_s2,0.,atol=1e-10,rtol=0))
                proposed=clock.transition(spec,previous,state[:2],state[2:],dt,ddq_rad_s2=split.human_motion_acceleration_rad_s2,acceleration_authority_valid=split.human_motion_valid,abort_reason=None,sample_time_s=observation.sample_timestamp_s,physical_time_s=now,captured_samples=wall.sampled_estimates[-max(2,int(dt/.005)+3):])
                if previous.phase is TaskPhase.RETURN and proposed.phase is TaskPhase.COMPLETE:
                    source=float(observation.sample_timestamp_s);guard=rt.causal_return_projection(spec,state,split.fast_motion_acceleration_rad_s2,split.human_motion_acceleration_rad_s2,fast_valid=split.fast_motion_valid,slow_valid=split.human_motion_valid,aligned=abs(split.sample_timestamp_s-source)<=1e-12,source_age_s=now-source,horizon_s=.010)
                    guard.update(source_sample_time_s=source,source_capture_ns=wall.source_ns(source),reference_ready=complete_ref,belief_sequence=b.sequence,observation_model_version=observation.human_model_version)
                    runtime.setdefault('return_projection_guards',[]).append(guard);complete_ref=complete_ref and guard['ready']
                task_state=reference_transition(spec,previous,proposed,dt,complete_ref,continuous_hold=bool(opts.get('robust_hold_reference',False)))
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
            phase=task_state.phase;key=registered_key if offers is None else model_key(b,sch.clearance_evaluator)
            x=reference(owner,wall,target_step);offset=state[:2]-x.q_rad
            ctx=dict(current_key=key,measured_state=state,current_clearance=actual_clearance,observed_jet=owner.sample(now),target_jet=x,target_step=target_step,epoch=now,observation=observation,interface=interface,measurement=measurement,phase=phase,expected_key=key)
            av=split.human_motion_acceleration_rad_s2;valid=split.human_motion_valid
            current_ix=0 if packet is None else min(len(packet.stops)-1,(target_step-owner.step_segments[-1][0])//wall.sensor_steps)
            stopreason=None;choice=None;req=None;record=None
            if resource.mode=='STOPPING':
                # Stop is latched. If the tracking offset moves, re-prove only the loaded stop suffix before writing it.
                if not next_ok(packet,x,offset,packet.stops[0]):
                    from light_packet import certify_boxes
                    from dataclasses import replace as packet_replace
                    suffix=owner.schedule.suffix(owner.elapsed(now)) if owner.elapsed(now)<owner.schedule.duration_s else schedule([jerk_piece(x,np.zeros(2),DT)],owner.schedule.candidate)
                    delta=abs(state[2:]-x.dq_rad_s)*DT+.5*(np.asarray(spec.task_joint_acceleration_limit_rad_s2)+lim.acceleration)*DT**2
                    low=offset-2*delta;high=offset+2*delta
                    with meter('brake_offset_refresh'):certify_boxes(suffix.plan.pieces,sch,b,low,high,0.)
                    packet=packet_replace(packet,low=low,high=high)
                result,last_receipt=tx.follow(ctx,packet)
            else:
                if canary_stop_after_s is not None and now-task_start>=canary_stop_after_s-1e-10:stopreason='CANARY'
                if phase_changed and phase is TaskPhase.HOLD:
                    cand=rt._candidate('P4_hold',phase,np.asarray(spec.outbound_goal_target_rad),np.zeros(2),spec)
                    norm=schedule([jerk_piece(x,np.zeros(2),DT)],cand)
                    choice=certify(norm,sch,b,lim,offset,.012,None,now);req=issue('HOLD');kind='HOLD'
                elif phase is not TaskPhase.HOLD and (phase_changed or not terminal) and (phase_changed or packet is None or target_step-owner.step_segments[-1][0]>=packet.normal.endpoint_native_steps) and not stopreason:
                    if packet is None:
                        base=loaded(tx)
                        if pending is None:
                            if start_attempts>=4:raise Denied('START_RESERVATIONS_EXHAUSTED')
                            start_attempts+=1
                            # Current loaded reference is constant. Reserve a target
                            # using its jet; get a new snapshot on every rebooking.
                            step=target_step+wall.sensor_steps*9
                            target_epoch=wall.origin_physics_s+step*wall.dt
                            import pickle
                            kw=build(x,target_epoch)
                            kw['_belief_blob']=pickle.dumps(b,protocol=5)
                            kw['_original_key']=key
                            kw['_source_owner']=base
                            kw['_fresh_start']=True
                            r=life.request('STAGE1G_P42_START',kw['source'],asynchronous=True)
                            due=wall.epoch_ns+step*wall.dt_ns
                            pending=(pool.submit(life.compute,r,worker,kw,False,due-2_000_000),r,base,step)
                        if target_step<pending[3]:
                            if seed is None or not seed.in_band(offset) or wall.clock()-wall.source_ns(seed.source)>65_000_000:
                                cand=rt._candidate('P42_loaded_hold',phase,x.q_rad,np.zeros(2),spec)
                                seed=certify(schedule([jerk_piece(x,np.zeros(2))],cand),sch,b,lim,offset,.001,None,measurement.sample_time_s)
                                import pickle
                                mapping=runtime['contract'].prepare(replace(cand,q_waypoint_rad=x.q_rad,dq_waypoint_rad_s=x.dq_rad_s))
                                seed.mappings=(pickle.dumps((spec,runtime['contract'].cuff_allocator),protocol=5),[mapping]*9)
                            elif target_step+60<pending[3] and wall.clock()-wall.applied_commands[wall.active_receipt_index]['source_capture_ns']>20_000_000:
                                try:
                                    _,r=tx.transact(seed.normal,seed,None,ctx,av,valid,task_state.phase_elapsed_s,False,False)
                                    tx.last_hold_receipt=r['receipt_index']
                                    row.update(receipt_index=r['receipt_index'],control_kind='START_HOLD')
                                except Denied:
                                    if tx.revoked:raise
                            continue
                    if pending is not None:
                        future,req,base,step=pending;pending=None
                        if not future.done() or tx.activation_identity!=base or target_step!=step:
                            life.finish(req,'NOT_ACTIVATED','LATE_OR_OWNER_CHANGED');release_worker.set();req=None;stopreason='WORKER_MISSED_HANDOFF'
                        else:
                            try:
                                choice,record=future.result()
                                if separate and record.get('source_owner')!=base:raise Denied('RESULT_OWNER_RECEIPT_MISMATCH')
                                if wall.scientific:
                                    life.receipt_versions[req.request_id]=life.version_provider()
                                    life.mark_once(req,'scientific_receipt_ns')
                            except (RuntimeError,ValueError,ArithmeticError) as err:tx._finish_failed(req,err);req=None;stopreason=str(err)
                    elif pool:
                        # The only startup owner is a stationary, loaded, C2-compatible local reference.
                        # Worker computes the first moving packet while the owner serves all eight ticks.
                        if np.any(x.dq_rad_s!=0) or np.any(x.ddq_rad_s2!=0):raise Denied('async_seed_requires_rest')
                        cand=rt._candidate('P4_startup_hold',phase,x.q_rad,np.zeros(2),spec)
                        s=schedule([jerk_piece(x,np.zeros(2))],cand)
                        choice=seed if seed is not None else certify(s,sch,b,lim,offset,.001,None,float(measurement.sample_time_s))
                        seed=None;req=issue('ASYNC_REST',choice.source);kind='ASYNC_REST'
                    else:
                        req=life.request('STAGE1G_P4_LOCAL',measurement.sample_time_s,asynchronous=False)
                        try:choice,record=life.compute(req,lambda:policy(**build(x,now)))
                        except (RuntimeError,ValueError,ArithmeticError) as err:
                            tx._finish_failed(req,err);req=None;stopreason=str(err)
                if packet is None and choice is None and stopreason and not tx.revoked:
                    loaded(tx)
                    continue
                if choice is not None:
                    if not next_ok(choice,x,offset,choice.stops[min(1,len(choice.stops)-1)]):
                        stopreason='NEXT_MARGIN_OR_RESOURCE'
                    if record is not None:
                        record.update(normal_plan_applied=False,request_id=req.request_id,time_s=now);decisions.append(record)
                    if not stopreason:
                        saved=(b,sch,runtime['observer'],loc['updater']);staged=None
                        if offers is not None and not phase_changed and packet is not None and record is not None:
                            staged=offers.stage(tx,choice,packet.stops[current_ix],measurement,observation,now)
                        if staged:
                            uu,bb,ss,oo,no,ni,choice=staged;change_model(bb,ss,oo,uu);ctx.update(observation=no,interface=ni,expected_key=choice.key)
                        try:
                            result,last_receipt=tx.write(choice.normal,choice,req,ctx,av,valid,task_state.phase_elapsed_s,normal=True)
                            packet=choice
                            if staged:offers.records[-1].update(outcome='ACTIVATED',receipt=last_receipt['receipt_index'])
                            if record is not None:
                                record['normal_plan_applied']=True;terminal=record['terminal'];kind=record['mode']
                                if terminal:events.append(dict(event='ORIGINAL_TERMINAL_SET_COMMIT',time_s=now,phase=phase.value))
                        except (ValueError,RuntimeError) as err:
                            tx._finish_failed(req,err)
                            if staged:
                                if not tx.revoked:change_model(*saved);ctx.update(observation=observation,interface=interface,expected_key=key)
                                offers.records[-1]['outcome']='WRITE_REJECTED'
                            if tx.revoked:raise
                            stopreason=str(err)
                    elif req:life.finish(req,'NOT_ACTIVATED',stopreason)
                elif packet is not None and not stopreason:
                    future_stop=packet.stops[min(current_ix+1,len(packet.stops)-1)]
                    if current_ix>=len(packet.stops)-1 and not (terminal or phase is TaskPhase.HOLD):stopreason='LAST_VALID_ENTRY'
                    elif not next_ok(packet,x,offset,future_stop):
                        # Reuse motion, nominal geometry and load. Renew only the shifted geometry when needed.
                        from light_packet import certify_boxes
                        from dataclasses import replace as packet_replace
                        delta=abs(state[2:]-x.dq_rad_s)*DT+.5*(np.asarray(spec.task_joint_acceleration_limit_rad_s2)+lim.acceleration)*DT**2
                        low=offset-3*delta;high=offset+3*delta
                        try:
                            with meter('offset_exception'):
                                elapsed=owner.elapsed(now)
                                suffix=owner.schedule.suffix(elapsed) if elapsed<owner.schedule.duration_s else packet.stops[current_ix]
                                certify_boxes([p for s in (suffix,*packet.stops[current_ix:]) for p in s.plan.pieces],sch,b,low,high,0.)
                            fresh=packet_replace(packet,low=low,high=high)
                            if not next_ok(fresh,x,offset,future_stop):raise Denied('reserve')
                            packet=fresh
                        except Denied:stopreason='LAST_VALID_ENTRY'
                    if not stopreason and pending is not None and current_ix==7:
                        fallback=packet.stops[8]
                        reservation=owner.step_segments[-1][0]+160
                        if (not tx.jet_same(reference(owner,wall,reservation),fallback.sample(0))
                            or not next_ok(packet,x,offset,fallback)):
                            stopreason='EARLY_BRAKE_RESERVE'
                        else:
                            events.append(dict(event='LAST_BRAKE_REFERENCE_VERIFIED',target=reservation,digest=fallback.digest))
                    if not stopreason and not terminal and phase is not TaskPhase.HOLD and current_ix<8:
                        estimate=wall.clock()-wall.source_ns(measurement.sample_time_s)
                        if estimate>1_850_000 or (current_ix==7 and pending is not None):
                            # Reserve the next service opportunity. The previous
                            # torque stays live; no receipt or simulated FAST write.
                            tx._context(owner.schedule,now,observation,measurement,phase,key)
                            if not packet.in_band(state[:2]-owner.sample(now).q_rad):raise Denied('HELD_OFFSET')
                            events.append(dict(event='FAST_SLOT_UNSERVED',target=target_step,sample_age_ns=estimate))
                            continue
                    if not stopreason:
                        try:result,last_receipt=tx.follow(ctx,packet)
                        except Denied as err:
                            # An unserved FAST grid actually holds the prior torque.
                            # Continue only inside the certified prefix and reserve
                            # two remaining brake opportunities. Never replay a tick.
                            if (not tx.revoked and str(err) in ('READY_PLUS_BUDGET_LATE','SERVICE_TARGET_MISSED','REGISTER_DEADLINE_MISSED')
                                and current_ix<7 and next_ok(packet,x,offset,packet.stops[current_ix+1])):
                                events.append(dict(event='MISSED_FAST_GRID',target=target_step,reason=str(err)))
                                continue
                            raise
                if stopreason:
                    if packet is None:
                        loaded(tx)
                        continue
                    if pending is not None:
                        _f,_r,_,_=pending;pending=None
                        if life.records()[_r.request_id]['outcome']=='PENDING':life.finish(_r,'NOT_ACTIVATED','STOP_LATCH')
                    stop=packet.stops[current_ix]
                    if wall.clock()+150_000>=wall.epoch_ns+target_step*wall.dt_ns:
                        events.append(dict(event='BRAKE_SLOT_ALREADY_LOST',step=target_step,branch=current_ix,trigger=stopreason))
                        raise Denied('NO_TIME_FOR_PREPARED_BRAKE')
                    req=issue('PREPARED_BRAKE')
                    tic=time.monotonic_ns()
                    result,last_receipt=tx.write(stop,packet,req,ctx,av,valid,task_state.phase_elapsed_s)
                    resource.mode='STOPPING';resource.stop_epoch_s=owner.schedule_epoch_s;resource.stop_duration_s=stop.duration_s;resource.stop_digest=stop.digest
                    resource.events.append(dict(reason=stopreason,requested_host_ns=tic,captured_host_ns=row['host_ns'],post_interval_host_ns=time.monotonic_ns(),epoch=now,receipt=last_receipt['receipt_index'],ref_v=x.dq_rad_s,ref_a=x.ddq_rad_s2,branch=current_ix))
                    kind='BRAKE'
                if pool and choice is not None and not stopreason and not terminal and phase is not TaskPhase.HOLD:
                    # Snapshot the original measurement captured before the current native interval. No plant access on worker.
                    from copy import deepcopy
                    target_epoch=owner.schedule_epoch_s+H
                    with meter('snapshot_copy'):
                        kw=build(packet.normal.sample(H),target_epoch)
                        if separate:
                            import pickle
                            kw['_belief_blob']=pickle.dumps(b,protocol=5)
                            kw['_original_key']=key
                            kw['_source_owner']=tx.activation_identity
                    r=life.request('STAGE1G_P4_ASYNC',kw['source'],asynchronous=True)
                    delay=args.miss_at is not None and now-task_start>=args.miss_at-1e-10
                    if delay:events.append(dict(event='INJECTED_WORKER_MISS',time_s=now,request_id=r.request_id))
                    deadline=wall.source_ns(target_epoch)-2_000_000
                    pending=(pool.submit(life.compute,r,worker,kw,delay,deadline),r,tx.activation_identity,owner.step_segments[-1][0]+160)
            row['control_kind']=kind
            command,execution=result;row.update(receipt_index=last_receipt['receipt_index'],native_steps=last_receipt['native_steps'],applied_torque_nm=last_receipt['command_torque_nm'],native_mode=last_receipt['supervisor_mode'],generalized_action_nm=execution['generalized_action_nm'],selected_force_n=command.force_total_n,selected_moment_nm=command.moment_total_nm)
            if len(trace)%100==0:
                print('D_PROGRESS',round(now-task_start,3),phase.value,'decisions',len(decisions),'ref_deg',np.degrees(x.q_rad),'resource',resource.mode,flush=True)
                dump('D_PROGRESS.json',dict(status=status,time_s=now,task_elapsed_s=now-task_start,decisions=len(decisions),events=events,resource=vars(resource)))
    except BaseException as error:
        attempt=runtime.get('last_execution_attempt',{});native_brake=attempt.get('mode')=='BRAKE'
        status=('SAFETY_FAILURE_NATIVE_BRAKE' if native_brake else 'RESOURCE_STOP_INCOMPLETE' if resource.mode=='STOPPING' else 'NATIVE_EXECUTION_FAILURE' if tx.revoked else 'CERTIFICATE_OR_RUNTIME_REJECTION')
        reason=repr(error);events.append(dict(event='EXCEPTION',time_s=float(plant.data.time),reason=reason,last_native_attempt=dict(start_physics_s=attempt.get('start_physics_s'),applied=attempt.get('applied'),native_steps=attempt.get('native_steps'),mode=attempt.get('mode')),realized_hard_safety_claim=False))
        format_error=error
    finally:
        if tick is not None:tick.__exit__(None,None,None)
        if not wall.scientific:
            try:wall.catch_up("pilot41_terminal_boundary",finalizing=True)
            except Exception as err:
                events.append(dict(event="FINAL_CATCHUP_FAILED",reason=repr(err)))
                status="NATIVE_EXECUTION_FAILURE";reason=repr(err)
            wall.end_ns=wall.clock();wall.active=False
        if format_error is not None:
            import traceback
            dump('D_EXCEPTION.json',dict(error=repr(format_error),traceback=''.join(traceback.format_exception(format_error))))
        if pool:
            release_worker.set()
            with meter('shutdown_wait'):pool.shutdown(wait=True,cancel_futures=True)
        dump('setup_clock.json',dict(epoch=wall.source_ns(task_start),handoff=runtime.get('p42_handoff_entry_ns'),entered=entered_ns,setup=setup_ns,service=first_service_ns))
        import tick42
        dump('context_reuse.json',dict(hits=tick42.hits[0],misses=tick42.hits[1]))
        dump('scheduled.json',runtime.get('scheduled_events',[]))
        dump('exclusive.json',report())
        if offers is not None:dump('model_offers.json',offers.records)
        life.fail_pending(reason or status)
        # Same scientific epoch end as native abort/completion; no implicit
        # host-time catch-up or extra physics after a terminal boundary.
        if wall.active:wall.end_ns=wall.clock();wall.active=False
        for n,record in deferred.items():dump(n,record)
        for rr in trace:
            if 'receipt_index' in rr:rr['native_steps']=wall.applied_commands[rr['receipt_index']]['native_steps']
        dump('D_TRACE.json',trace);dump('D_DECISIONS.json',decisions);dump('D_EVENTS.json',events);dump('D_RESOURCE.json',vars(resource));dump('D_NATIVE_OWNERSHIP.json',tx.journal)
        result=dict(status=status,reason=reason,evidence=runtime.get('stage1g_evidence','ORIGINAL_MODEL_LIVE'),task_elapsed_s=float(plant.data.time)-task_start,task_native_steps=wall.steps-task_start_steps,total_session_native_steps=wall.steps,total_clock_s=float(plant.data.time),wall_s=time.monotonic()-start_wall,phase=task_state.phase.value,hold_completed=task_state.outbound_hold_completed,decisions=len(decisions),accepted_optimized_decisions=sum(d['selected'] is not None and bool(d.get('normal_plan_applied',False)) for d in decisions),observations=len(trace),model_updates_TASK=sum(r['outcome']=='ACTIVATED' for r in offers.records) if offers else 0,identifier_residual_updates_TASK=sum(r['outcome']=='ACTIVATED' for r in offers.records) if offers else 0,measurement_residual_evaluations=len(decisions),resource=vars(resource),terminal_events=[e for e in events if e['event']=='ORIGINAL_TERMINAL_SET_COMMIT'],last_observed_state=None if not trace else trace[-1]['estimated_state'])
        dump('D_RESULT.json',result)
    return result
