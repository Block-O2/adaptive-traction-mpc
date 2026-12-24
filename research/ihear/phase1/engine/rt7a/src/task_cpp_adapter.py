"""TASK v1 adapter. No reference to a live solver, wall session, callback or port in core."""
import math
from types import SimpleNamespace as Box
from dataclasses import replace
import numpy as np
import mujoco
from scipy.spatial.transform import Rotation
from common import P, speed, lab, rigid, require, handoff
import kernels, prepared, admission
from traction_mpc_stage5.architecture_recovery_v2 import functional_benchmark as fb
import fast_native, bat6, local_kernels, task_core

def freeze(x):
    a=np.asarray(x,dtype=np.float64,order='C')
    return np.frombuffer(a.tobytes(),dtype=np.float64).reshape(a.shape)

def bind(c):
    m=lab.mo
    g=m.geometry
    h=m.rom_human
    r=c.r.track_robot
    p=c.r.view_d5
    for ids in (r.qpos_indices,r.dof_indices,r.joint_ids,r.actuator_ids):
        assert np.array_equal(ids,np.arange(6))
    assert r.attachment_site_id==0 and p.translational_velocity_feedback_source=='robot_joint_cuff_jacobian'
    assert np.array_equal(P.MAXT,p.torque_limits_nm)
    # The D5b snapshot restores tuple-valued ROM parameters as lists. Compare
    # every scalar and all array bytes, then normalize container type only.
    frozen=P.model.rom_human
    converted={k:tuple(v) for k,v in vars(frozen).items() if isinstance(v,list)}
    assert prepared.compatible(m,replace(P.model,rom_human=replace(frozen,**converted)))
    b=np.empty(mujoco.mj_sizeModel(r.model),np.uint8)
    mujoco.mj_saveModel(r.model,None,b)
    gg=speed.ex.DEFAULT_LOW_LEVEL_COMMAND_GAINS
    a=lab.alloc
    u=c.d['autonomous_recovery_options']
    assert gg.control_dt_s==.005 and u['incremental_clearance_response'] and u['incremental_window_wrench_baseline']
    assert u['receipt_reference_governor'] and not u.get('incremental_conservative_shank',False)
    assert all(n not in u for n in ('requested_acceleration_fraction','combined_acceleration_fraction'))
    constants=kernels.mount(kernels.original_constants,dict(r=rigid,np=np,math=math))
    envelope=rigid.RigidTableReferenceEnvelopeV1(g)
    params=constants(P.envp)
    assert constants(envelope).tobytes()==params.tobytes()
    px,pz,axis=g.plane_x_world,g.plane_z_world,g.joint_axis_world
    cfg=dict(params=params,px=px,pz=pz,axis=axis,axes=[px,pz,axis],hip=g.hip_plane_m,origin=g.origin_world_m,
             basis=np.column_stack((px,pz)),world=speed.ca.sagittal_wrench_to_world_matrix(np.zeros(2),m),
             radius=P.radius,beta=m.beta,lo=h.q_min_rad,hi=h.q_max_rad,weights=m.residual_weights_nm,
             soft=[h.soft_limit_margin_rad,h.soft_limit_numerical_tolerance_rad,h.soft_limit_boundary_torque_nm,
                   h.soft_limit_damping_nms_rad,m.residual_limit_nm],
             kp=c.h.position_gain,kd=c.h.velocity_gain,acc=P.ACC,rom=P.ROM,vmax=P.V,limits=P.MAXT,
             gains=[gg.position_n_per_m,gg.velocity_ns_per_m,gg.orientation_nm_per_rad,gg.angular_velocity_nms_per_rad,
                    gg.posture_nm_per_rad,gg.posture_damping_nms_per_rad,gg.cartesian_damping,gg.feedback_component_limit_n,
                    gg.translational_force_gate_n,gg.force_gate_tolerance_n,gg.control_dt_s],
             options=[u['incremental_acceleration_fraction'],u['clearance_response_s'],u['clearance_adverse_acceleration_m_s2']],
             reserve=[handoff.sch.reference_velocity_fraction,handoff.sch.reference_acceleration_fraction],
             cost=[a.config.resultant_force_weight,a.config.cylindrical_surface_effort_weight],
             op=a.surface_model.minimum_norm_operator,attachment=p.attachment_from_cuff.translation,
             joint=r.joint_limits_rad,neutral=p.neutral_robot_q)
    cfg={k:freeze(v) for k,v in cfg.items()}
    cfg.update(length=g.thigh_length_m,distance=g.cuff_distance_m,offset=g.cuff_offset_rad,
               scale=fb.STATE_RESIDUAL_VELOCITY_SCALE_RAD_S,force=P.I['force'],moment=P.I['moment'],
               supervisor=c.d['supervisor'].config.force_gate_n)
    la=np.linalg._umath_linalg
    fun=dict(pose=bat6.pose,poses=bat6.poses,preview=bat6.preview,rebase=bat6.rebase,cross=local_kernels.cross3,
             margins=fast_native.table_margins,features=fast_native.state_features4,reg=fast_native.regressor2,
             jac=fast_native.planar_jacobian,rigid=fast_native.validate_rigid,cos=np.cos,sin=np.sin,det=np.linalg.det,
             rotation=Rotation.from_matrix,inv=la.inv,solve=la.solve,solve1=la.solve1,lstsq=np.linalg.lstsq,
             einsum=np._core.multiarray.c_einsum)
    global template
    cfg.update(sequence=lab.key[0],previous=freeze(m.beta))
    ctx=task_core.create(b.tobytes(),cfg,fun)
    template=(ctx,cfg,fun)
    return ctx

def refresh(m,cl,key):
    # Copy immutable robot constants and the existing function table. Only
    # update human parameters, geometry and the corresponding clearance bounds.
    blob,base,fun=template
    g=m.geometry
    constants=kernels.mount(kernels.original_constants,dict(r=rigid,np=np,math=math))
    params=constants(cl.envelope)
    radius=P.radius.copy()
    radius[2:]+=g.cuff_distance_m-P.dist
    cfg=dict(base,beta=freeze(m.beta),weights=freeze(m.residual_weights_nm),params=freeze(params),
        origin=freeze(g.origin_world_m),hip=freeze(g.hip_plane_m),length=g.thigh_length_m,
        distance=g.cuff_distance_m,offset=g.cuff_offset_rad,radius=freeze(radius),
        world=freeze(speed.ca.sagittal_wrench_to_world_matrix(np.zeros(2),m)),sequence=key[0],
        previous=freeze(lab.belief.beta))
    return task_core.refresh(blob,cfg)

class Native:
    def __init__(self,c):
        self.c=c
        self.ctx=bind(c)
        self.fallback=0
    def pack(self,x,j,loaded=None):
        c=self.c
        f,p=x.f,x.plan
        m,it=f.meas,f.it
        if loaded is None:
            cand=replace(p.s.candidate,q_waypoint_rad=j[0],dq_waypoint_rad_s=j[1])
            loaded=c.prepared_map(cand)
        target=loaded.reference.world_from_cuff
        pose=loaded.execution_target.robot_cuff_target.world_from_cuff
        cert=c.tool(pose,pose,count=2)
        require(prepared.compatible(m.control_robot_q_rad,m.robot_q_rad) and
                prepared.compatible(m.control_robot_dq_rad_s,m.robot_dq_rad_s),'CONTROL_ENCODER')
        age=m.arrival_time_s-m.control_velocity_sample_time_s
        header=(2,f.t,x.dt,x.since,f.k==p.begin,f.k,x.parent,x.step,p.lease.begin,p.lease.end,x.model,x.version,bool(cert['feasible']),self.c.first,lab.belief.sequence)
        header+= (getattr(c,'fade_start',-1000),getattr(c,'offset',None))
        return (header,f.obs.as_array(),f.fast,j,it.human_position_world_m,it.human_rotation_world,
                it.human_velocity_world_m_s,it.human_angular_velocity_world_rad_s,it.measured_force_world_n,
                it.measured_moment_world_nm,m.robot_q_rad,m.robot_dq_rad_s,m.attachment_position_m,
                m.attachment_rotation_matrix,m.attachment_angular_velocity_rad_s,target.translation,target.rotation,
                x.prev.tau,x.prev.f,x.prev.m,x.prev.p,x.samples,
                tuple((z['time_s'],z['force'],z['moment'],z['point']) for z in x.response),x.stamp,x.valid,age)
    def __call__(self,x,j):
        # Unobserved contracts, non-TRACK and intervention retain the full P1 behavior.
        try:
            if x.mode!='TRACK':raise ValueError('FULL_FILTER_REQUIRED')
            packet=self.pack(x,j)
            raw=task_core.compute(self.ctx,packet)
        except ValueError as error:
            if str(error) not in ('FULL_FILTER_REQUIRED','CONTROL_ENCODER'):raise
            self.fallback+=1
            return self.c.original(x,j)
        return self.unpack(x,j,packet,raw)
    def unpack(self,x,j,packet,r):
        require(r['identity'] is packet[0],'IDENTITY')
        f=x.f
        ok,held,pd_limit,active,box,gap,gap_ok,res,allocated,unsat=r['flags']
        gate,jac,u,tau=r['final']
        cmd=speed.ex.ExecutableCommandPreview(*(a[0].copy() for a in r['cmd'][:13]),float(gate[0]),float(gate[1]),
                                               bool(gate[2]),jac,u,tau,.005)
        pt=f.it.human_position_world_m
        force=r['baseline'][:3]
        moment=r['baseline'][3:]
        start=x.stamp-x.dt
        contributions=[dict(x.response[i],interval_start_s=l,interval_end_s=h,weight=w,moment_about_current_human_point_nm=m)
                       for i,l,h,w,m in r['rows']]
        history=dict(start_s=start,end_s=x.stamp,current_causal_human_point_m=pt.copy(),contributions=contributions,
            averaged_command_force_n=force.copy(),averaged_command_moment_nm=moment.copy(),
            scope='receipt-duration-weighted commanded wrench; not measured transmitted force or a future response bound')
        inc=dict(scope='measured fast acceleration plus nominal incremental command wrench response; not a physical safety certificate',
            source_sample_s=x.stamp,measurement_window_s=x.dt,
            consumer='campaign incremental controller feedback; overrides historical shadow-only consumer classification',
            previous_command_source_sample_s=x.prev_s,previous_command_receipt_physics_s=x.prev_t,
            previous_receipt_inside_measurement_window=bool(x.prev_t>start+1.e-12),
            baseline_scope='causal measured aggregate response; may mix commands within the 5ms window',
            window_command_baseline=history,baseline_command_force_n=force.copy(),
            baseline_command_moment_about_current_human_point_nm=moment.copy(),
            measured_rad_s2=f.fast.copy(),raw_rad_s2=r['raw'],projected_rad_s2=r['adjusted'].copy(),internal_bound_rad_s2=r['bound'],
            action_correction_nm=r['correction'],previous_robot_point_m=x.prev.p.copy(),current_estimated_human_point_m=pt.copy(),
            active=bool(active),observation_model_version=f.obs.human_model_version,response_model_sequence=x.model,
            response_model_beta=lab.mo.beta.copy(),response_mass_matrix=r['mass'],final_command_prediction_rad_s2=r['post'],
            post_filter_box_satisfied=bool(box))
        q=r['cf']
        opt=self.c.d['autonomous_recovery_options']
        clearance=dict(gap_m=float(q[0]),gap_velocity_m_s=q[1],model_gap_gradient_m_rad=q[2:4].copy(),
            model_curvature_m_s2=float(q[4]),joint_acceleration_box_rad_s2=r['bound'].copy(),
            response_s=opt['clearance_response_s'],adverse_acceleration_m_s2=opt['clearance_adverse_acceleration_m_s2'],
            required_gap_acceleration_m_s2=q[5],requested_acceleration_rad_s2=r['req'],adjusted_acceleration_rad_s2=r['adjusted'],
            correction_nm=r['cf_delta'],active=bool(q[6]),constraint_satisfied=np.bool_(q[7]),
            response_center='causal_incremental_total_command',post_filter_predicted_gap_acceleration_m_s2=float(gap),
            post_filter_gap_constraint_satisfied=bool(gap_ok))
        motion=dict(execution_time_s=f.t,reference_source='actual apply receipts with ZOH',anchor_dq_rad_s=r['anchor'],
                    acceleration_rad_s2=r['motion'].copy(),history_valid=bool(ok),held=bool(held))
        return Box(j=j,cmd=cmd,status='SAFE_UNCHANGED',mode='TRACK',same=True,unsat=bool(unsat),geom=self.c.cert,
            pd=(r['pd'],r['action'],r['margin'],r['motion'],bool(ok),bool(held),bool(pd_limit)),inc=inc,
            clearance=clearance,motion=motion,pred=(P.Segment(*r['y']),P.Segment(*r['z']),history),
            solver='SAFE_ACTION',proof=admission.signature(cmd),filter=(r['action'].copy(),r['s'],r['s'].copy(),r['null'],
            0.,0.,0.,0.,float(res),bool(res<=1.e-9)),allocated=float(allocated))
