"""Private Scientific process only. Keep the exact numpy norm and failure order."""
import numpy as np
import local_kernels as k
base_cross=np.cross
def cross(a,b,*args,**kwargs):
    if not args and not kwargs:
        z=k.cross3(a,b)
        if z is not None:return z
    return base_cross(a,b,*args,**kwargs)
reasons=(None,'NONFINITE_NATIVE','NATIVE_PHYSICAL_CLEARANCE','NATIVE_ROM','NATIVE_HUMAN_VELOCITY','NATIVE_HUMAN_ACCELERATION','NATIVE_ROBOT_LIMIT','NATIVE_TORQUE')
def monitor(g,limits,original):
    # Advanced indexing, current fields, input conversion and output allocation remain timed.
    p=g.plant;d=p.data;w=p._interface_value.human_wrench_world
    z=k.monitor(d.geom_xmat[g.ids,8],d.geom_xpos[g.ids,2],g.size.ravel(),g.capsules,
        d.ctrl[p.actuator_ids],d.qpos[p.robot_qpos_indices],d.qvel[p.robot_dof_indices],
        d.qpos[p.human_qpos_indices],d.qvel[p.human_dof_indices],d.qacc[p.human_dof_indices],w,
        np.asarray(p.human.q_min_rad),np.asarray(p.human.q_max_rad),
        np.asarray(g.spec.task_joint_velocity_limit_rad_s),np.asarray(g.spec.task_joint_acceleration_limit_rad_s2),
        np.asarray(limits),p.model.jnt_range[p.robot_joint_ids].ravel(),np.asarray(p.torque_limits_nm),
        d.geom_xpos[p.bed_geom_id,2],d.time,g.wall.active_receipt_index)
    if z is None:
        g.b_fallback+=1
        return original(g)
    row,code=z;g.native.append(row)
    if code in (1,2):g.fail(reasons[code])
    if p._unintended_contact_pairs():g.fail('NATIVE_CONTACT')
    if d.eq_active[p.weld_id]:g.fail('WELD_ACTIVE')
    if code:g.fail(reasons[code])
    if np.linalg.norm(w[:3])>g.config['cuff_force_limit_n']:g.fail('NATIVE_FORCE')
    if np.linalg.norm(w[3:])>g.config['cuff_moment_limit_nm']:g.fail('NATIVE_MOMENT')
