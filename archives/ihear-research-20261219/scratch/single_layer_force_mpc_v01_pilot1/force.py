"""Exact-form batch arithmetic of the existing scalar D predictor."""
import numpy as np


def wrench_batch(model, q, v, a):
    q1,q2 = q.T
    v1,v2 = v.T
    a1,a2 = a.T
    phi = q1-q2
    c,s = np.cos(q2),np.sin(q2)
    b = model.beta
    tau = np.stack([
        b[0]*a1-b[1]*a2+b[2]*(2*c*a1-c*a2+s*(-2*v1*v2+v2**2))
        +b[3]*np.cos(q1)+b[4]*np.cos(phi)+b[5]*q1-b[7]+b[9]*v1,
        b[1]*(-a1+a2)+b[2]*(-c*a1+s*v1**2)-b[4]*np.cos(phi)+b[6]*q2-b[8]+b[10]*v2], axis=1)
    h = model.rom_human
    m = h.soft_limit_margin_rad
    lo = np.asarray(h.q_min_rad)+m-h.soft_limit_numerical_tolerance_rad
    hi = np.asarray(h.q_max_rad)-m+h.soft_limit_numerical_tolerance_rad
    below = np.maximum((lo-q)/m,0.)
    above = np.maximum((q-hi)/m,0.)
    tau -= h.soft_limit_boundary_torque_nm*(below**3-above**3)
    tau -= h.soft_limit_damping_nms_rad*(below**2*np.maximum(-v,0.)-above**2*np.maximum(v,0.))
    tau += model.state_residual_nm(np.concatenate([q,v],axis=1))
    g = model.geometry
    def perpendicular(theta):
        return -np.sin(theta)[:,None]*g.plane_x_world+np.cos(theta)[:,None]*g.plane_z_world
    thigh = g.thigh_length_m*perpendicular(q1)
    shank = g.cuff_distance_m*perpendicular(phi)
    projected = thigh/np.sqrt(2.)
    denom = np.einsum('ni,ni->n',projected,projected)
    if np.any(denom<=1e-18):
        raise RuntimeError('estimated rigid-cuff allocation is singular')
    f = projected*((tau[:,0]+tau[:,1])/np.sqrt(2.)/denom)[:,None]
    my = (tau[:,0]-tau[:,1]-np.einsum('ni,ni->n',thigh+2*shank,f))/2
    return np.concatenate([f,-my[:,None]*g.joint_axis_world],axis=1)

