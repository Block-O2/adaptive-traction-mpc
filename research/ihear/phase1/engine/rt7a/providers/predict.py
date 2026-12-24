"""Two adjacent commands. No plant, time advance, output or authorization."""
from base import *
from dataclasses import dataclass
from scientific_guard import ScientificGuard
from traction_mpc_stage5.full3d_adaptive_integration_v1 import rigid_table_reference as rigid
import accel
# Retain the tested C++ 3-vector path in this isolated, single-threaded process.
np.cross=accel.cross
def bind_model():
    global model,envp,length,geom,dist,tool,radius
    model,envp=models()
    length=model.geometry.thigh_length_m
    geom=rigid.STAGE5_GEOMETRY
    # Bounding radius around knee for each geometric element of the frozen planar reference.
    dist=model.geometry.cuff_distance_m
    tool=np.linalg.norm(geom.end_effector_from_cuff.translation)
    assert np.array_equal(envp.geometry.plane_z_world,[0,0,1]) and envp.geometry.plane_x_world[2]==0
    assert not any(envp.cuff_reference_translation_world_m)
    radius=np.array([0.,envp.shank_length_upper_m,dist+rigid.SLEEVE_HALF_LENGTH_M+rigid.SLEEVE_OUTER_RADIUS_M,
     dist+geom.cuff_bar_length_m/2+geom.cuff_bar_radius_m,dist+2*tool+.018])
bind_model()
class Deny(Exception):pass
def deny(reason):raise Deny(reason)
@dataclass(frozen=True,slots=True)
class State:
    q:np.ndarray
    v:np.ndarray
    a:np.ndarray
    w:np.ndarray
    pt:np.ndarray
@dataclass(frozen=True,slots=True)
class Command:
    tau:np.ndarray
    f:np.ndarray
    m:np.ndarray
    p:np.ndarray
@dataclass(frozen=True,slots=True)
class Segment:
    q:np.ndarray
    v:np.ndarray
    a:np.ndarray
    w:np.ndarray
    poses:np.ndarray
    gap:np.ndarray
    bound:np.ndarray
    velocity:np.ndarray
    def margins(self):
        return np.r_[np.min(np.minimum(self.poses-ROM[:,0],ROM[:,1]-self.poses),axis=0),
                     V-self.velocity,ACC-abs(self.a),I['force']-np.linalg.norm(self.w[:3]),
                     I['moment']-np.linalg.norm(self.w[3:]),self.gap]
def decode(data):
    data.flags.writeable=False
    def command(i):return Command(data[i:i+6],data[i+6:i+9],data[i+9:i+12],data[i+12:i+15])
    return State(data[:2],data[2:4],data[4:6],data[6:12],data[12:15]),command(15),command(30),command(45)
def original(row,now,k):
    # Complete frozen D5 write guard with a no-output sink. No artificial timestamp
    # for the next observation. Only the already observed current interval is checked.
    x,prev,cur,nxt=row
    prior=dict(applied=True,native_steps=20,end_physics_s=now,command_torque_nm=prev.tau,
        selected_command_force_total_n=prev.f,selected_command_moment_total_nm=prev.m,
        command_source_robot_point_m=prev.p,receipt_index=2010+k)
    obs=NS(as_array=lambda:np.concatenate((x.q,x.v)),sample_timestamp_s=now)
    inter=NS(measured_force_world_n=x.w[:3],measured_moment_world_nm=x.w[3:],human_position_world_m=x.pt)
    meas=NS(sample_time_s=now,attachment_position_m=nxt.p)
    split=NS(sample_timestamp_s=now,fast_motion_valid=True,fast_motion_acceleration_rad_s2=x.a)
    g=NS(current=(obs,inter,meas),wall=NS(applied_commands={2010+k:prior},active_receipt_index=2010+k,sensor_steps=20,dt=dt),
        plant=NS(data=NS(time=now),last_joint_torque=prev.tau),runtime=dict(model=model,monitor=NS(latest=split)),
        env=envp,tx=NS(revoked=False),spec=NS(task_joint_velocity_limit_rad_s=V,task_joint_acceleration_limit_rad_s2=ACC),
        config=dict(cuff_force_limit_n=I['force'],cuff_moment_limit_nm=I['moment']),rom=ROM,fast=[],fail=deny,writer=lambda cmd:None)
    # The raw unclipped array was not serialized. Filter status and original
    # saturation decision must be checked independently in replay. Benchmark the
    # comparison with a separate same-value buffer only; never prove it by this copy.
    c=NS(force_total_n=cur.f,moment_total_nm=cur.m,joint_torque_command_nm=cur.tau,unclipped_joint_torque_nm=cur.tau.copy())
    def call():
        g.fast.clear()
        ScientificGuard.write(g,c)
        return g.fast[0]
    return call
def advance(x,old,u,attachment):
    # Same energetic quantity as the existing guard: executable wrench for each
    # distinct joint torque, not a second inverse torque estimator.
    old_m=old.m+np.cross(old.p-x.pt,old.f)
    new_m=u.m+np.cross(attachment-x.pt,u.f)
    df=u.f-old.f;dm=new_m-old_m
    a=x.a+np.linalg.solve(model.mass_matrix(x.q),model.geometry.generalized_input_from_wrench(x.q,df,dm))
    return (x.q+(x.v+.5*a*T)*T,x.v+a*T,a,x.w+np.concatenate((df,dm)))
def poses(q,v,a,end):
    turn=np.clip(np.divide(-v,a,out=np.zeros_like(v),where=a!=0),0,T)
    return np.vstack((q,q+(v+.5*turn[:,None]*a)*turn[:,None],end))
def limit(qs,vel,a,w,gap):
    if not (np.isfinite(qs).all() and np.isfinite(a).all() and np.isfinite(vel).all() and np.isfinite(w).all() and np.isfinite(gap).all()):deny('NONFINITE')
    if min(gap)<0:deny('CLEARANCE')
    if (qs<ROM[:,0]).any() or (qs>ROM[:,1]).any():deny('ROM')
    if (vel>V).any():deny('VELOCITY')
    if (abs(a)>ACC).any():deny('ACCELERATION')
    if np.linalg.norm(w[:3])>I['force']:deny('FORCE')
    if np.linalg.norm(w[3:])>I['moment']:deny('MOMENT')
def sweep(v,ve):
    # Conditional on the predicted quadratic only. Endpoint distance <= T/2.
    z=(length*max(abs(v[0]),abs(ve[0]))+radius*max(abs(v[0]-v[1]),abs(ve[0]-ve[1])))*(T/2)
    z[0]=0. # fixed proximal installation bound, subject to ROM and registered plane
    return z
def segment(x,y,qs,gaps):
    q,v,a,w=y
    vel=np.maximum(abs(x.v),abs(v))
    low=gaps-sweep(x.v,v)
    limit(qs,vel,a,w,low)
    return Segment(q,v,a,w,qs,gaps,low,vel)
def ready(row):
    x,prev,cur,nxt=row
    for u in (cur,nxt):
        if not np.isfinite(u.tau).all() or (abs(u.tau)>MAXT).any():deny('TORQUE')
    if not np.isfinite(x.w).all():deny('NONFINITE')
    if np.linalg.norm(x.w[:3])>I['force']:deny('MEASURED_FORCE')
    if np.linalg.norm(x.w[3:])>I['moment']:deny('MEASURED_MOMENT')
def next_state(y):
    q,v,a,w=y
    return State(q,v,a,w,model.geometry.cuff_pose(q).translation)
def one(x,y):
    qs=poses(x.q,x.v,y[2],y[0])
    gaps=np.array([min(z) for z in envp.margins(qs).values()])
    return segment(x,y,qs,gaps)
def shifted(row):
    # When the checked current prediction actually exists, only extend its endpoint.
    row,prepared=row
    x,prev,cur,nxt=row
    if not np.isfinite(nxt.tau).all() or (abs(nxt.tau)>MAXT).any():deny('TORQUE')
    mid=next_state(prepared)
    return one(mid,advance(mid,cur,nxt,nxt.p))
def fused(row):
    x,prev,cur,nxt=row
    ready(row)
    first=advance(x,prev,cur,nxt.p)
    mid=next_state(first)
    second=advance(mid,cur,nxt,nxt.p)
    a=poses(x.q,x.v,first[2],first[0])
    b=poses(mid.q,mid.v,second[2],second[0])
    # One fixed-size evaluation of the existing geometry, shared transition point.
    zz=np.array(list(envp.margins(np.vstack((a,b[1:]))).values()))
    return segment(x,first,a,zz[:,:4].min(1)),segment(mid,second,b,zz[:,3:].min(1))
def unshifted(row):
    x,prev,cur,nxt=row
    return one(x,advance(x,prev,nxt,nxt.p))
def prior(row):
    x,prev,cur,nxt=row
    return one(x,advance(x,prev,cur,nxt.p))
