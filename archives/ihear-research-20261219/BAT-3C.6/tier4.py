"""Last round. Bind original C++ cross3 in both prediction segments.
Preserve sensor identity, measured robot configuration and per-arm state."""
from speed import *
from traction_mpc_stage5 import cr12_robot as cr
from traction_mpc_stage5.full3d_adaptive_integration_v1 import activation_validation as av
class PredOps:
    def __init__(self,v):
        self.__dict__.update(vars(v))
        self.cross=pred.accel.cross
def current(f):
    z=f.obs.as_array()
    if z.shape!=(4,):return original_frame(f)
    return pred.State(z[:2],z[2:],f.fast,np.concatenate((f.it.measured_force_world_n,f.it.measured_moment_world_nm)),f.it.human_position_world_m)
original_frame=lab.Frame.current
# Two slices are copied to preserve the original 6x6 output order. No position,
# velocity, constraint, Jacobian, load or STOP result is carried across events.
robot=cr.CR12TorqueRobot
jac0=robot.attachment_jacobian
def jac(self):
    if self.model.nv!=6 or self.dof_indices.shape!=(6,):return jac0(self)
    buf=getattr(self,'_bat6_jac',None)
    if buf is None:buf=self._bat6_jac=np.zeros((6,6))
    else:buf.fill(0.)
    mujoco.mj_jacSite(self.model,self.data,buf[:3],buf[3:],self.attachment_site_id)
    return buf[:,self.dof_indices].copy(order='F')
original_eval=geom.PlanarCuffGeometry.estimate_state
def estimate(self,position_world_m,rotation_world_from_cuff,linear_velocity_world_m_s,angular_velocity_world_rad_s):
    if np.shape(linear_velocity_world_m_s)!=(3,) or np.shape(angular_velocity_world_rad_s)!=(3,):
        return original_eval(self,position_world_m,rotation_world_from_cuff,linear_velocity_world_m_s,angular_velocity_world_rad_s)
    q=self.estimate_q(position_world_m,rotation_world_from_cuff)
    mat=np.empty((6,2));mat[:3]=self.translational_jacobian_world(q)
    mat[3:,0]=-self.joint_axis_world;mat[3:,1]=self.joint_axis_world
    twist=np.concatenate((np.asarray(linear_velocity_world_m_s,dtype=float),np.asarray(angular_velocity_world_rad_s,dtype=float)))
    return np.concatenate((q,np.linalg.lstsq(mat,twist,rcond=None)[0]))
# Finite proof plus the same term order. No horizon or limit changes.
projection0=av.causal_return_projection
def projection():
    src=inspect.getsource(projection0)
    assert 'np.r_[x, fast, slow, target]' in src
    src=src.replace('np.r_[x, fast, slow, target]','np.concatenate((x,fast,slow,target))')
    ns=dict(projection0.__globals__)
    exec(compile(src,'<bat6-projection>','exec'),ns)
    return ns[projection0.__name__]
fourth=[(pred,'np',PredOps(pred.np)),(lab.Frame,'current',current),
        (robot,'attachment_jacobian',jac),(geom.PlanarCuffGeometry,'estimate_state',estimate),
        (av,'causal_return_projection',projection())]
