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

def run(loc,out,*,canary_stop_after_s=None):
    out=Path(out);runtime=loc['runtime'];plant=runtime['plant'];wall=runtime['wall_session'];life=runtime['plan_lifecycle'];spec=loc['spec'];b=loc['updater'].snapshot();sch=from_scheduler(loc['scheduler']);config=loc['config'];clearance=loc['clearance'];opts=runtime['autonomous_recovery_options']
    if not wall.scientific:raise RuntimeError('STAGE1G_ONLY_SCIENTIFIC_MODE_QUALIFIED')
    from model_transaction import Offers
    arm=loc.get('qualification_arm')
    if arm not in ('commissioning_only','continual_adaptive'):raise RuntimeError('IDENTIFIER_MODE_CHANGED')
    offers=Offers(float(plant.data.time)) if arm=='continual_adaptive' else None
    epoch=float(plant.data.time);task_start=epoch;task_start_steps=wall.steps;task_state=loc['task_state'];last_time=epoch;ref=loc['reference_state'];acc=loc['reference_acceleration']
    owner=NativeReferenceOwner((ref[:2],ref[2:],acc),runtime=runtime,epoch_s=epoch);tx=MovingTransaction(runtime,owner,sch,b);resource=ResourceExecution(epoch)
    runtime['stage1g_transaction']=tx;runtime['stage1g_phase']=task_state.phase
    clock=NewTaskClock(projected_dwell=runtime['sensor_task_clock'].projected_dwell);runtime['sensor_task_clock']=clock
    lim=Limits(np.asarray(spec.task_joint_velocity_limit_rad_s)*sch.reference_velocity_fraction,np.asarray(spec.task_joint_acceleration_limit_rad_s2)*sch.reference_acceleration_fraction,np.c_[b.human_model().q_min_rad,b.human_model().q_max_rad])
    coordinates=Phase(ref[:2],spec.outbound_goal_target_rad);next_decision=epoch;terminal=False;trace=[];decisions=[];events=[];last_receipt=None;status='RUNNING';reason=None;start_wall=time.monotonic()
    def dump(n,x):(out/n).write_text(json.dumps(rt._jsonable(x),indent=2,allow_nan=False))
    def activate_or_stop(req,proposal,cov,*,now,observation,interface,measurement,split,phase,key):
        nonlocal b,sch
        # A changed candidate can have a larger next-event stop reserve than
        # its incumbent. Check the actually proposed suffix before its write,
        # including first activation and HOLD-to-RETURN.
        stop_request=canary_stop_after_s is not None and now-task_start>=canary_stop_after_s-1e-10
        action=resource.decide(now,cov,request_stop=stop_request,reason='CANARY_BOUNDARY' if stop_request else 'PROPOSAL_RESOURCE_RESERVE')
        if action=='START_STOP':
            life.finish(req,'NOT_ACTIVATED','PREPARED_RESOURCE_STOP_TAKES_PRECEDENCE')
            stop_req=life.request('STAGE1G_PROPOSAL_RESOURCE_STOP',measurement.sample_time_s,asynchronous=False);life.compute(stop_req,lambda:None)
            result,receipt=tx.stop(stop_req,proposal,cov,epoch=now,observation=observation,interface=interface,measurement=measurement,phase=phase,phase_elapsed_s=task_state.phase_elapsed_s,expected_key=key)
            resource.applied(now,cov.at(0.),receipt);return result,receipt,False
        staged=None
        if offers is not None and phase in (TaskPhase.OUTBOUND,TaskPhase.RETURN) and not phase_changed:
            staged=offers.prepare(tx,proposal,current,measurement,observation,key,task_state.phase_elapsed_s,now,resource)
        if staged is not None:
            trial,nb,ns,no,ni,observer,nkey,ncov=staged
            saved=(b,sch,runtime['observer'],loc['updater'])
            def publish(bb,ss,oo,uu):
                nonlocal b,sch
                b,sch=bb,ss
                loc['updater']=uu
                runtime['observer']=oo
                runtime['model']=bb.human_model()
                runtime['model_sequence']=bb.sequence
                runtime['contract'].human_model=runtime['model']
                tx.scheduler=ss
                tx.belief=bb
            publish(nb,ns,observer,trial)
            try:
                result,receipt=tx.activate(req,proposal,epoch=now,observation=no,interface=ni,measurement=measurement,observed_a=split.human_motion_acceleration_rad_s2,acceleration_valid=split.human_motion_valid,phase_elapsed_s=task_state.phase_elapsed_s,phase=phase,expected_key=nkey,coverage=ncov)
            except BaseException:
                if not tx.revoked:publish(*saved)
                offers.records[-1]['outcome']='WRITER_REJECTED'
                raise
            assert tx.owner.model_key==nkey and receipt['native_steps']==20
            offers.records[-1].update(outcome='ACTIVATED',receipt=receipt['receipt_index'])
            return result,receipt,True
        result,receipt=tx.activate(req,proposal,epoch=now,observation=observation,interface=interface,measurement=measurement,observed_a=split.human_motion_acceleration_rad_s2,acceleration_valid=split.human_motion_valid,phase_elapsed_s=task_state.phase_elapsed_s,phase=phase,expected_key=key,coverage=cov)
        return result,receipt,True
    dump('D_HANDOFF.json',dict(epoch=epoch,reference=ref,acceleration=acc,phase=task_state.phase.value,belief_sequence=b.sequence,beta=b.beta,mode=arm,all_limits=vars(spec),resource_limit_s=30.,canary_stop_after_s=canary_stop_after_s))
    try:
        while True:
            truth,measurement=rt._capture_boundary(runtime);now=float(plant.data.time)
            # Identical commissioning_only identifier semantics: no beta or
            # identifier residual-weight updates during TASK. Measurement-only
            # objective residual is separately logged on each decision.
            current_b=loc['updater'].snapshot()
            if model_key(current_b,sch.clearance_evaluator)!=model_key(b,sch.clearance_evaluator):raise RuntimeError('UNEXPECTED_COMMISSIONING_ONLY_MODEL_CHANGE')
            runtime['model']=b.human_model();runtime['model_sequence']=b.sequence;runtime['contract'].human_model=runtime['model'];sch.human_model=runtime['model']
            observation,interface=runtime['observer'].update(measurement,runtime['model'],human_model_version=f'belief_{b.sequence}');state=observation.as_array()
            if offers is not None:offers.observe(loc,observation,interface,runtime['model'])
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
            trace.append(row)
            if hard:status='SAFETY_FAILURE';reason=hard;break
            if resource.mode=='STOPPING':
                task_state=stopping_task_state(spec,task_state,dt)
                if task_state.phase is TaskPhase.ABORTED:status='TASK_PROTECTION_FAILURE';reason=task_state.abort_reason;break
            if resource.finished(now,owner,last_receipt):status='CENSORED_RESOURCE_STOP_EXECUTED';reason=resource.events[0]['reason'];break
            if now-task_start>=30.+1e-10:status='RESOURCE_STOP_INCOMPLETE';reason='BUDGET_EXHAUSTED_WITHOUT_EXECUTED_STOP';break
            phase_changed=False
            if resource.mode=='RUNNING':
                previous=task_state;goal=np.asarray(spec.start_return_target_rad if previous.phase is TaskPhase.RETURN else spec.outbound_goal_target_rad)
                endpoint=None if owner.schedule is None else owner.schedule.sample(owner.schedule.duration_s)
                endpoint_receipt=bool(last_receipt is not None and last_receipt.get('applied') and last_receipt.get('supervisor_mode')=='TRACK' and last_receipt.get('native_steps')==20 and endpoint is not None and np.array_equal(last_receipt.get('q_ref_rad'),endpoint.q_rad) and np.array_equal(last_receipt.get('dq_ref_rad_s'),endpoint.dq_rad_s) and np.array_equal(last_receipt.get('stage1g_reference_acceleration_rad_s2'),endpoint.ddq_rad_s2))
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
            phase=task_state.phase;key=model_key(b,sch.clearance_evaluator);offset=state[:2]-x.q_rad
            if resource.mode=='STOPPING':
                result,last_receipt=tx.emit(epoch=now,observation=observation,interface=interface,measurement=measurement,phase=phase,expected_key=key)
            else:
                current=(stationary(x.q_rad,phase,spec) if phase_changed and phase is TaskPhase.HOLD else None if phase_changed else remaining(owner,now,phase,spec))
                if current is not None:
                    # Current offset is re-evaluated before each physical tick.
                    current_events=prepare_events(current,sch,b,offset,task_state.phase_elapsed_s,now,through_s=.005)
                    stop_request=canary_stop_after_s is not None and now-task_start>=canary_stop_after_s-1e-10
                    current_certificate=certificate(current,sch,b,offset);current_valid=current_certificate['feasible']
                    priority_action=None
                    if not current_valid:
                        events.append(dict(event='CURRENT_REFERENCE_REVALIDATION_FAILED',time_s=now,digest=current.digest,offset=offset,certificate=current_certificate))
                        # A rejected future completion tail is not a realized
                        # hard violation. At this SAME frozen physical epoch,
                        # try a fully certified C2 replacement before writing.
                        # The already-prepared current stop remains the fallback.
                        if not stop_request and not terminal and phase in (TaskPhase.OUTBOUND,TaskPhase.RETURN):priority_action=resource.decide(now,current_events)
                        may_replace=priority_action=='CONTINUE'
                        if may_replace:
                            initial=State(coordinates.sign*(x.q_rad-coordinates.start),coordinates.sign*x.dq_rad_s,coordinates.sign*x.ddq_rad_s2)
                            residual,residual_record=measured_residual(runtime['model'],observation,interface,split.human_motion_acceleration_rad_s2)
                            req=life.request('STAGE1G_SAME_EPOCH_REVALIDATION_REPLACEMENT',measurement.sample_time_s,asynchronous=False)
                            events.append(dict(event='SAME_EPOCH_REPLACEMENT_ATTEMPT',time_s=now,request_id=req.request_id,source_sample_s=measurement.sample_time_s))
                            try:
                                proposal,cov,record=life.compute(req,lambda:optimize(initial=initial,phase=coordinates,limits=lim,task_phase=phase,belief=b,scheduler=sch,residual=residual,offset=offset,incumbent=current,epoch_s=now,phase_elapsed_s=task_state.phase_elapsed_s,replace_invalid_incumbent=True))
                                record.update(time_s=now,phase=phase.value,residual_measurement=residual_record,request_id=req.request_id,normal_plan_applied=False,revalidation_replacement=True);decisions.append(record)
                                result,last_receipt,record['normal_plan_applied']=activate_or_stop(req,proposal,cov,now=now,observation=observation,interface=interface,measurement=measurement,split=split,phase=phase,key=key)
                                command,execution=result;row.update(receipt_index=last_receipt['receipt_index'],native_steps=last_receipt['native_steps'],applied_torque_nm=last_receipt['command_torque_nm'],native_mode=last_receipt['supervisor_mode'],generalized_action_nm=execution['generalized_action_nm'],selected_force_n=command.force_total_n,selected_moment_nm=command.moment_total_nm)
                                events.append(dict(event='SAME_EPOCH_REPLACEMENT_APPLIED' if record['normal_plan_applied'] else 'REPLACEMENT_PROPOSAL_RESOURCE_STOP',time_s=now,request_id=req.request_id,receipt=last_receipt['receipt_index'],baseline_feasible=record['baseline_feasible'],new_certificate_feasible=record['certificate']['feasible']))
                                next_decision=now+.100;continue
                            except (ValueError,RuntimeError) as error:
                                tx._finish_failed(req,error);events.append(dict(event='SAME_EPOCH_REPLACEMENT_REJECTED',time_s=now,request_id=req.request_id,error=str(error)))
                                if tx.revoked:raise
                    stop_reason='CANARY_BOUNDARY' if stop_request else 'CURRENT_REFERENCE_REVALIDATION' if not current_valid else 'RESOURCE_RESERVE'
                    decision=priority_action if priority_action=='START_STOP' else resource.decide(now,current_events,request_stop=stop_request or not current_valid,reason=stop_reason)
                    if decision=='START_STOP':
                        req=life.request('STAGE1G_PREPARED_RESOURCE_STOP',measurement.sample_time_s,asynchronous=False);life.compute(req,lambda:None)
                        result,last_receipt=tx.stop(req,current,current_events,epoch=now,observation=observation,interface=interface,measurement=measurement,phase=phase,phase_elapsed_s=task_state.phase_elapsed_s,expected_key=key)
                        resource.applied(now,current_events.at(0.),last_receipt)
                        row.update(receipt_index=last_receipt['receipt_index'],native_steps=last_receipt['native_steps'],applied_torque_nm=last_receipt['command_torque_nm']);continue
                if phase is TaskPhase.HOLD:
                    if owner.schedule is None:raise RuntimeError('HOLD_MISSING_REFERENCE')
                    if phase_changed:
                        cov=prepare_events(current,sch,b,offset,task_state.phase_elapsed_s,now,through_s=.100)
                        req=life.request('STAGE1G_HOLD_ENTRY',measurement.sample_time_s,asynchronous=False);life.compute(req,lambda:None)
                        result,last_receipt,_=activate_or_stop(req,current,cov,now=now,observation=observation,interface=interface,measurement=measurement,split=split,phase=phase,key=key)
                    else:result,last_receipt=tx.emit(epoch=now,observation=observation,interface=interface,measurement=measurement,phase=phase,expected_key=key)
                else:
                    if not terminal and at_goal(spec,x.q_rad,x.dq_rad_s,coordinates.goal):
                        terminal=True;events.append(dict(event='ORIGINAL_TERMINAL_SET_COMMIT',time_s=now,phase=phase.value,reference_q_rad=x.q_rad,reference_v_rad_s=x.dq_rad_s))
                    if not terminal and now>=next_decision-1e-10:
                        initial=State(coordinates.sign*(x.q_rad-coordinates.start),coordinates.sign*x.dq_rad_s,coordinates.sign*x.ddq_rad_s2)
                        residual,residual_record=measured_residual(runtime['model'],observation,interface,split.human_motion_acceleration_rad_s2)
                        req=life.request('STAGE1G_JOINT_CONTINUOUS_U',measurement.sample_time_s,asynchronous=False)
                        try:
                            proposal,cov,record=life.compute(req,lambda:optimize(initial=initial,phase=coordinates,limits=lim,task_phase=phase,belief=b,scheduler=sch,residual=residual,offset=offset,incumbent=current,epoch_s=now,phase_elapsed_s=task_state.phase_elapsed_s))
                            record.update(time_s=now,phase=phase.value,residual_measurement=residual_record,request_id=req.request_id,normal_plan_applied=False);decisions.append(record)
                            result,last_receipt,record['normal_plan_applied']=activate_or_stop(req,proposal,cov,now=now,observation=observation,interface=interface,measurement=measurement,split=split,phase=phase,key=key)
                        except (ValueError,RuntimeError) as error:
                            tx._finish_failed(req,error);events.append(dict(event='REPLAN_REJECTED',time_s=now,error=str(error)))
                            if tx.revoked or current is None:raise
                            if not certificate(current,sch,b,offset)['feasible']:raise RuntimeError('NO_VALID_FORWARD_CONTINUATION') from error
                            result,last_receipt=tx.emit(epoch=now,observation=observation,interface=interface,measurement=measurement,phase=phase,expected_key=key)
                        next_decision=now+.100
                    else:result,last_receipt=tx.emit(epoch=now,observation=observation,interface=interface,measurement=measurement,phase=phase,expected_key=key)
            command,execution=result;row.update(receipt_index=last_receipt['receipt_index'],native_steps=last_receipt['native_steps'],applied_torque_nm=last_receipt['command_torque_nm'],native_mode=last_receipt['supervisor_mode'],generalized_action_nm=execution['generalized_action_nm'],selected_force_n=command.force_total_n,selected_moment_nm=command.moment_total_nm)
            if len(trace)%100==0:
                print('D_PROGRESS',round(now-task_start,3),phase.value,'decisions',len(decisions),'ref_deg',np.degrees(x.q_rad),'resource',resource.mode,flush=True)
                dump('D_PROGRESS.json',dict(status=status,time_s=now,task_elapsed_s=now-task_start,decisions=len(decisions),events=events,resource=vars(resource)))
    except BaseException as error:
        attempt=runtime.get('last_execution_attempt',{});native_brake=attempt.get('mode')=='BRAKE'
        status=('SAFETY_FAILURE_NATIVE_BRAKE' if native_brake else 'RESOURCE_STOP_INCOMPLETE' if resource.mode=='STOPPING' else 'NATIVE_EXECUTION_FAILURE' if tx.revoked else 'CERTIFICATE_OR_RUNTIME_REJECTION')
        reason=repr(error);events.append(dict(event='EXCEPTION',time_s=float(plant.data.time),reason=reason,last_native_attempt=dict(start_physics_s=attempt.get('start_physics_s'),applied=attempt.get('applied'),native_steps=attempt.get('native_steps'),mode=attempt.get('mode')),realized_hard_safety_claim=False))
        import traceback
        dump('D_EXCEPTION.json',dict(error=reason,traceback=traceback.format_exc()))
    finally:
        if offers is not None:dump('model_offers.json',offers.records)
        life.fail_pending(reason or status)
        # Same scientific epoch end as native abort/completion; no implicit
        # host-time catch-up or extra physics after a terminal boundary.
        wall.end_ns=wall.clock();wall.active=False
        dump('D_TRACE.json',trace);dump('D_DECISIONS.json',decisions);dump('D_EVENTS.json',events);dump('D_RESOURCE.json',vars(resource));dump('D_NATIVE_OWNERSHIP.json',tx.journal)
        result=dict(status=status,reason=reason,evidence=runtime.get('stage1g_evidence','ORIGINAL_MODEL_LIVE'),task_elapsed_s=float(plant.data.time)-task_start,task_native_steps=wall.steps-task_start_steps,total_session_native_steps=wall.steps,total_clock_s=float(plant.data.time),wall_s=time.monotonic()-start_wall,phase=task_state.phase.value,hold_completed=task_state.outbound_hold_completed,decisions=len(decisions),accepted_optimized_decisions=sum(d['selected'] is not None and bool(d.get('normal_plan_applied',False)) for d in decisions),observations=len(trace),model_updates_TASK=sum(r['outcome']=='ACTIVATED' for r in offers.records) if offers else 0,identifier_residual_updates_TASK=sum(r['outcome']=='ACTIVATED' for r in offers.records) if offers else 0,measurement_residual_evaluations=len(decisions),resource=vars(resource),terminal_events=[e for e in events if e['event']=='ORIGINAL_TERMINAL_SET_COMMIT'],last_observed_state=None if not trace else trace[-1]['estimated_state'])
        dump('D_RESULT.json',result)
    return result
