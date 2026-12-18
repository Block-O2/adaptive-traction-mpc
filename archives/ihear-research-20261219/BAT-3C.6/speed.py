"""Isolated single-thread bindings. No edits to shared source files.
A0=frozen. A1=fixed-size numerical work. A2=exact polynomial & content reuse.
"""
from policy import *
sys.path[:0]=[str(Path.cwd()),str(Path('../BAT-3C.5').resolve())]
import bat6,lab,math,inspect
from traction_mpc_stage3 import executable_command as ex
from traction_mpc_stage4 import cuff_allocator as ca,estimator_v2 as geom,safety_filter as sf
from traction_mpc_stage5 import loaded_execution as le, human_waypoint_shadow as hw, split_acceleration_monitor as sp
import exact_runtime_reference as er
from fractions import Fraction as Rat
from collections import Counter
stats=Counter()
pose0=geom.PlanarCuffGeometry.cuff_pose
alloc0=ca.CuffAwareSagittalAllocator._prepare_factors
batch0=le._RobotCuffReferencePointAllocator.allocate_wrenches_batch
prev0=ex.preview_executable_commands_batch
poses0=pred.poses
sample0=er.ExactSchedule.sample
digest0=er.ExactSchedule.digest
matrix0=ca.sagittal_allocation_matrix
calc0=lab.Feedback.calc
event=None
class Ops:
    def __init__(self,o): self.__dict__.update(vars(o));self.allclose=near
def near(a,b,*args,**kw):
    if not args and kw=={'atol':1e-12,'rtol':0.}:
        v=bat6.near(a,b)
        if v is not None:return v
    return np.allclose(a,b,*args,**kw)
def vector(original):
    def fn(name,value,length):
        v=bat6.vec(value,length)
        if v is None:return original(name,value,length)
        return v
    return fn
def geomkey(g):
    return (id(g),g.thigh_length_m,g.origin_world_m.tobytes(),g.plane_x_world.tobytes(),g.plane_z_world.tobytes(),
            g.joint_axis_world.tobytes(),g.hip_plane_m.tobytes(),g.knee_to_cuff_in_cuff_m.tobytes())
def pose(g,q_rad):
    q=q_rad
    if type(q) is not np.ndarray or q.shape!=(2,) or q.dtype!=np.float64:return pose0(g,q)
    if event is not None:
        k=('pose',geomkey(g),q.tobytes())
        if k in event:return event[k]
    v=bat6.pose(q,g.hip_plane_m,g.origin_world_m,g.plane_x_world,g.plane_z_world,g.joint_axis_world,
                g.thigh_length_m,g.cuff_distance_m,g.cuff_offset_rad)
    if v is None:return pose0(g,q)
    out=geom.RigidTransform(*v)
    if event is not None:event[k]=out
    return out
def matrix(q_rad,human):
    if event is None or not hasattr(human,'geometry') or type(q_rad) is not np.ndarray or q_rad.dtype!=np.float64 or q_rad.shape!=(2,):
        return matrix0(q_rad,human)
    k=('B',geomkey(human.geometry),q_rad.tobytes())
    if k not in event:event[k]=matrix0(q_rad,human)
    return event[k]
def factors(self,q_rad,human):
    if event is None or self is not alloc or human is not mo or type(q_rad) is not np.ndarray or q_rad.dtype!=np.float64 or q_rad.shape!=(2,):
        return alloc0(self,q_rad,human)
    op=self.surface_model.minimum_norm_operator
    k=('factors',geomkey(human.geometry),q_rad.tobytes(),self.config.resultant_force_weight,
        self.config.cylindrical_surface_effort_weight,op.shape,op.dtype.str,op.tobytes())
    if k not in event:event[k]=alloc0(self,q_rad,human)
    else:stats['shared_factors']+=1
    return event[k]
def calc(self,f,candidate,j):
    global event
    assert event is None
    event={}
    try:return calc0(self,f,candidate,j)
    finally:event=None
def batch(self,actions_nm,q_rad,human_model):
    if self.human_cuff_allocator is alloc and type(actions_nm) is np.ndarray and actions_nm.shape==(1,2):
        w=alloc.allocate_wrenches_batch(actions_nm,q_rad,human_model)
        v=bat6.rebase(w,self.robot_from_human_world_m)
        if v is not None:return v
        return le.human_cuff_wrench_to_robot_cuff_command(w,np.broadcast_to(self.robot_from_human_world_m,(len(w),3)))
    return batch0(self,actions_nm,q_rad,human_model)
def preview(context,allocator_wrenches_world):
    c=context
    v=bat6.preview(allocator_wrenches_world,c.force_position_n,c.force_velocity_n,c.raw_force_position_n,
       c.raw_force_velocity_n,c.feedback_force_before_clipping_n,c.feedback_force_after_clipping_n,
       c.feedback_force_clipping_delta_n,c.moment_orientation_nm,c.moment_angular_velocity_nm)
    if v is None:return prev0(c,allocator_wrenches_world)
    norm=np.linalg.norm(v[3],axis=1)
    margin=c.gains.translational_force_gate_n-norm
    good=norm<=(c.gains.translational_force_gate_n+c.gains.force_gate_tolerance_n)
    u=c.joint_torque_base_nm[None,:]+v[13]@c.robot_attachment_jacobian
    tau=np.clip(u,-c.torque_limits_nm[None,:],c.torque_limits_nm[None,:])
    return ex.ExecutableCommandBatchPreview(*v[:13],norm,margin,good,c.robot_attachment_jacobian.copy(),u,tau,c.gains.control_dt_s)
def turns(q,v,a,end):
    out=bat6.poses(q,v,a,end,pred.T)
    return poses0(q,v,a,end) if out is None else out

# Static arithmetic only. Encode H and every coefficient as exact integers.
# No sampled reference table, prediction or future value is stored.
def rational_states(s,t):
    if not np.isfinite(t) or t<0:return sample0(s,t)
    pieces=s.plan.pieces
    rem=Rat(float(t));p=pieces[-1];local=er.piece_time(p)
    if t<s.duration_s:
        for part in pieces:
            h=er.piece_time(part)
            if rem<=h:p=part;local=rem;break
            rem-=h
    h=er.piece_time(p);r=local/h
    a,b=r.numerator,r.denominator
    signs=s.coordinates.sign
    rows=[np.empty(2) for i in range(3)]
    for j,c in enumerate(p.coefficients):
        sign=float(signs[j])
        if abs(sign)!=1 or not all(type(x) is Rat for x in c):return sample0(s,t)
        origin,scale=float(s.coordinates.start[j]).as_integer_ratio()
        # Integer simultaneous Horner recurrence f, f', f'' with denominator D*b^i.
        D=math.lcm(*(x.denominator for x in c))
        f=v=w=0;power=1
        for x in reversed(c):
            w=w*a+2*v*b
            v=v*a+f*b
            f=f*a+x.numerator*(D//x.denominator)*power
            power*=b
        den=D*(power//b);sg=int(sign)
        rows[0][j]=(sg*f*scale+origin*den)/(den*scale)
        rows[1][j]=(sg*v*h.denominator)/(den*h.numerator)
        rows[2][j]=(sg*w*h.denominator**2)/(den*h.numerator**2)
    return er.ScheduledHumanReferenceSample(*rows)

# One measured event per scope. No cross-event reuse, including at an Owner change.
jetstore=None
def jet6(self,t):
    if jetstore is None:return sample0(self,t)
    # Under this private call boundary only Task.read and Lean.open share a point.
    k=(id(self),float(t),digest6(self))
    if k not in jetstore:jetstore[k]=rational_states(self,t)
    z=jetstore[k]
    return er.ScheduledHumanReferenceSample(z.q_rad.copy(),z.dq_rad_s.copy(),z.ddq_rad_s2.copy())
digests={}
def digest6(s):
    # Compare the exact repr inputs including signed zero and all rational limbs.
    # Fall through for any foreign field or container type.
    c=s.coordinates
    if type(s.plan) is not er.ExactPlan or type(s.plan.pieces) is not tuple:return digest0.fget(s)
    k=id(s)
    sig=(id(s.plan),s.version,s.endpoint_native_steps,s.candidate.phase.value,
         c.start.shape,c.start.dtype.str,c.start.tobytes(),c.goal.shape,c.goal.dtype.str,c.goal.tobytes(),
         tuple((type(p),repr(p.duration),repr(getattr(p,'exact_duration',None)),
                tuple(tuple((x.numerator,x.denominator) if type(x) is Rat else (type(x),repr(x))
                  for x in row) for row in p.coefficients)) for p in s.plan.pieces))
    old=digests.get(k)
    if old and old[0] is s and old[1]==sig:return old[2]
    d=digest0.fget(s)
    if len(digests)>=4:digests.clear()
    digests[k]=(s,sig,d)
    return d
def begin_frame():
    global jetstore
    jetstore={}
def end_frame():
    global jetstore
    jetstore=None
bindings=[
 (geom.PlanarCuffGeometry,'cuff_pose',pose),(lab.Feedback,'calc',calc),
 (ca.CuffAwareSagittalAllocator,'_prepare_factors',factors),
 (le._RobotCuffReferencePointAllocator,'allocate_wrenches_batch',batch),
 (ca,'sagittal_allocation_matrix',matrix),(le,'sagittal_allocation_matrix',matrix),
 (le,'preview_executable_commands_batch',preview),(sf,'preview_executable_commands_batch',preview),
 (le,'_vector',vector(le._vector)),(sp,'_vector',vector(sp._vector)),(hw,'np',Ops(hw.np)),(pred,'poses',turns)]
extra=[(er.ExactSchedule,'sample',jet6),(er.ExactSchedule,'digest',property(digest6))]
orig={(m,n):getattr(m,n) for m,n,x in bindings+extra}
def enable(arm):
    for m,n,x in bindings:setattr(m,n,x if arm>=1 else orig[m,n])
    for m,n,x in extra:setattr(m,n,x if arm>=2 else orig[m,n])
    for m,n,x in third:setattr(m,n,x if arm>=3 else orig[m,n])
    for m,n,x in fourth:setattr(m,n,x if arm>=4 else orig[m,n])
from tier3 import third
from tier4 import fourth
orig.update({(m,n):getattr(m,n) for m,n,x in third+fourth})
