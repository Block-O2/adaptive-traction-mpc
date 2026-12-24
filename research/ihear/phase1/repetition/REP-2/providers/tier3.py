"""Measured hot paths. Specialize a one-row unchanged filter only after original tests.
Use original operation sequence and original safety fallback for every intervention."""
from speed import *
from traction_mpc_stage5.full3d_adaptive_integration_v1 import clearance_feedback as cf,applied_reference_history as hist
import tick42,dataclasses
from time import perf_counter
class Split(Ops):
    def __init__(self,base):
        super().__init__(base);self.isclose=self.close
    @staticmethod
    def close(a,b,*args,**kw):
        if not args and kw=={'atol':1e-10,'rtol':0.0} and type(a) in (float,np.float64) and type(b) in (float,np.float64) and math.isfinite(a) and math.isfinite(b):
            return abs(a-b)<=1e-10
        return np.isclose(a,b,*args,**kw)
# Seven rows, identical q +/- epsilon and q +/- dq*epsilon.
orig_correction=cf.clearance_acceleration_correction
def batched():
    src=inspect.getsource(orig_correction)
    left=src.index('    gp = env.margins')
    right=src.index('    required =',left)
    new=src[:left]+"""    rows = np.empty((7,2))
    rows[:2]=q[None,:]+basis
    rows[2:4]=q[None,:]-basis
    rows[4]=q+eps*dq
    rows[5]=q
    rows[6]=q-eps*dq
    values=env.margins(rows)['sleeve_m']
    grad=(values[:2]-values[2:4])/(2*eps)
    directional=(values[4]-2*values[5]+values[6])/(eps*eps)
"""+src[right:]
    ns=dict(orig_correction.__globals__)
    exec(compile(new,'<bat6-7-sleeve>','exec'),ns)
    return ns[orig_correction.__name__]
sleeve=batched()
def correction(model,state,acceleration,interface,limits,**kw):
    fn=sleeve if (model is mo and not kw.get('protect_conservative_shank',False) and state.shape==(4,) and state.dtype==np.float64 and np.isfinite(state).all()) else orig_correction
    return fn(model,state,acceleration,interface,limits,**kw)
def fields(t):
    h,r=t.human_cuff_target,t.robot_cuff_target
    a,b=h.world_from_cuff,r.world_from_cuff
    vals=(t.q_rad,t.dq_rad_s,a.translation,a.rotation,h.linear_velocity_world_m_s,h.angular_velocity_world_rad_s,
          b.translation,b.rotation,r.linear_velocity_world_m_s,r.angular_velocity_world_rad_s,t.nominal_interface_displacement_human_m,
          t.nominal_interface_rotation_human_rad,t.support_human_cuff_wrench_world,t.support_robot_cuff_command_wrench_world)
    return (type(t),type(h),type(r),type(a),type(b),h.reference_point,r.reference_point,t.nominal_interface_model_version,
            tuple((type(v),v.dtype.str,v.shape,v.strides,v.tobytes()) for v in vals))
class Key:
    @staticmethod
    def dumps(t,protocol=5):
        if type(t) is le.Stage5LoadedExecutionTarget:return fields(t)
        return pickle.dumps(t,protocol=protocol)
oldfilter=sf.filter_executable_commands_batch
def filter_one(context,actions_nm):
    start=perf_counter();a=actions_nm;c=context
    if type(a) is not np.ndarray or a.shape!=(1,2) or a.dtype!=np.float64 or not np.isfinite(a).all():
        return oldfilter(c,a)
    w=sf._nominal_wrenches(c,a)
    if w.shape!=(1,6):return oldfilter(c,a)
    s=np.linalg.lstsq(c.world_mapping,w.T,rcond=None)[0].T
    wr=np.linalg.norm(w-np.einsum("ij,kj->ki",c.world_mapping,s),axis=1)
    tr=np.linalg.norm(np.einsum("ij,kj->ki",c.allocation_matrix,s)-a,axis=1)
    v=preview(c.command_context,w)
    if not (np.isfinite(wr[0]) and wr[0]<=1e-10 and np.isfinite(tr[0]) and tr[0]<=1e-9 and v.feasible[0]):
        return oldfilter(c,a)
    # The original explicitly restores these two arrays to the nominal values.
    # Preserve separate writable command buffers but do not solve the same preview twice.
    v2=ex.ExecutableCommandBatchPreview(*(z.copy() if isinstance(z,np.ndarray) else z for z in vars(v).values()))
    return sf.ExecutableForceFilterBatchResult(a.copy(),np.full(1,sf.SAFE_UNCHANGED,dtype='<U20'),w,w.copy(),s,s.copy(),
        c.sagittal_null_vector.copy(),np.zeros(1),np.zeros(1),np.zeros(1),np.zeros(1),tr,tr<=1e-9,v,v2,1000*(perf_counter()-start))
third=[(sp,'np',Split(sp.np)),(hist,'np',Ops(hist.np)),(cf,'clearance_acceleration_correction',correction),
       (tick42,'pickle',Key),(sf,'filter_executable_commands_batch',filter_one)]
