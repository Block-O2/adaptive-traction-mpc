"""Actual pre-existing support controller, valid only for the static interval.
Original STARTUP_SUPPORT law, plus TRACK supervisor, physical veto, receipt owner
and reference governor. No trajectory, planning, learned state or D task output.
"""
import numpy as np
from common import require,rt
from traction_mpc_stage5.full3d_adaptive_integration_v1.runtime import SAFE_ACTION,SAFE_UNCHANGED,velocity_box,tool_increment_certificate

def hold(d,*,observation,interface,measurement,candidate,actuation_enabled,mapped_override=None):
    w=d['wall_session'];h=d['contract'];p=d['plant'];t=observation.sample_timestamp_s
    require(w.phase_records[-1]['phase']=='STATIC_SUPPORT' and actuation_enabled and
        candidate.execution_context is rt.WaypointExecutionContext.STARTUP_SUPPORT
        and np.array_equal(candidate.q_waypoint_rad,h.spec.start_return_target_rad)
        and not candidate.dq_waypoint_rad_s.any() and not d.get('plan_to_activate')
        and not d.get('model_transfer') and t==measurement.sample_time_s==p.data.time,'ONLY_STATIONARY_SUPPORT')
    m=h.prepare(candidate) if mapped_override is None else mapped_override
    require(m.candidate is candidate,'SUPPORT_MAPPING')
    # The same loaded equilibrium and PD as _initialize_loaded_runtime. No
    # inactive motion correction is inserted in the commanded support.
    u=h.command(plant=p,measurement=measurement,observation=observation,interface_state=interface,mapped_waypoint=m,
                action_transform=d.get('support_carry'))
    sup=d['supervisor']
    sup.bind_loaded_execution(observation,interface,m.execution_target)
    dec=sup.command(plant=p,measurement=measurement,estimated_state=observation.as_array(),human_model=d['model'],
        cuff_allocator=d['allocator'],track_reference=m.reference,proposed_action_nm=u.generalized_action_nm,
        mpc_status=SAFE_ACTION,proposed_filter_result=u.filter_result)
    require(dec.executable_preview is not None and dec.mode=='TRACK' and
            u.filter_result.status==SAFE_UNCHANGED and dec.safety_filter and dec.safety_filter.get('status')==SAFE_UNCHANGED,
            'STATIC_FILTER_OR_BRAKE')
    cmd=dec.executable_preview.command
    r=m.execution_target.robot_cuff_target;pose=r.world_from_cuff
    geom=tool_increment_certificate(d['last_aligned_robot_reference'],pose)
    require(geom['feasible'] and cmd.feasible and np.allclose(cmd.joint_torque_command_nm,
            cmd.unclipped_joint_torque_nm,atol=1e-10,rtol=0),'STATIC_EXECUTABLE')
    hist=h.reference_motion_history
    q,v=candidate.q_waypoint_rad,candidate.dq_waypoint_rad_s
    limits=h.spec.task_joint_acceleration_limit_rad_s2
    hist.validate_at_apply(q,v,limits)
    lo,hi=velocity_box(hist,limits)
    require(np.all((v>=lo-2e-14)&(v<=hi+2e-14)),'REFERENCE_HOLD_20MS_ACCELERATION_LIMIT')
    a=w.prepare_apply(cmd,source_sample_time_s=t)
    hist.validate_at_apply(q,v,limits)
    a.update(validation_model_version=str(observation.human_model_version),validation_state=observation.as_array().copy(),
        validation_reference_q_rad=q.copy(),validation_reference_dq_rad_s=v.copy(),supervisor_mode=dec.mode)
    def commit(receipt):
        effective=float(w.plant.data.time)
        point=measurement.attachment_position_m.copy()
        require(receipt is a and a['applied'] and abs(effective-t-.005)<1.e-10,'STATIC_COMMIT')
        d['command_response_history'].record(effective,t,cmd.force_total_n,cmd.moment_total_nm,point,receipt_index=a['receipt_index'])
        hist.commit_applied(effective,q,v)
        a.update(selected_command_force_total_n=cmd.force_total_n.copy(),selected_command_moment_total_nm=cmd.moment_total_nm.copy(),
            command_source_robot_point_m=point,session_response_receipt_index=a['receipt_index'],mode=str(dec.mode),
            robot_target_position_m=pose.translation.copy(),robot_target_rotation=pose.rotation.copy(),robot_target_geometry=geom,
            q_ref_rad=q.copy(),dq_ref_rad_s=v.copy(),reference_effective_physics_s=effective,filter_status=dec.safety_filter['status'])
        d.update(last_command=cmd,last_command_robot_position_m=point,last_command_source_sample_s=t,
            last_command_receipt_physics_s=effective,last_executed_generalized_action_nm=dec.action_nm.copy(),
            last_aligned_robot_reference=pose,last_action_executable_verified=True)
        emitted=d.setdefault('emitted_robot_reference_history',[])
        emitted.append(dict(time_s=effective,apply_ns=a['apply_ns'],source_sample_time_s=t,mode=str(dec.mode),pose=pose,
            twist=np.r_[r.linear_velocity_world_m_s,r.angular_velocity_world_rad_s],q_ref_rad=q.copy()))
        if d.get('alignment_remove_pending'):
            require(geom['feasible'] and a['receipt_index']==1 and d['startup_alignment_active'],'STATIC_ALIGNMENT')
            d['startup_alignment_record']['removal']=dict(**d.pop('alignment_remove_pending'),apply_ns=a['apply_ns'],actual_physics_time_s=effective)
            d['startup_alignment_active']=False
    w.apply(cmd,lambda:p.apply_executable_command(cmd),source_sample_time_s=t,commit=commit,catchup=False,prepared=a)
    w.next_control_tick()
    d['last_execution_attempt']=dict(last_actual_robot_tau_nm=w.plant.last_joint_torque.copy(),source_sample_time_s=t)
    return cmd,dec
