from __future__ import annotations
from common import CausalMeasurementLayer, InterfaceAwareHumanStateObserver, P, copy, dataclass, enum, handoff, inspect, lab, math, np, policy, replace, require, planner, revised, rt, service6, speed, study, sys, table, textwrap, types, upper

class Boundary:
    def __init__(self,w):
        layer=w.runtime['measurement_layer']
        self.layer=CausalMeasurementLayer(layer.case,w.plant.observe(),layer.preprocessing)
        self.observer=InterfaceAwareHumanStateObserver()
        self.monitor=rt.SplitAccelerationMonitorV1()
        self.count=0
    def read(self,w):
        d=w.runtime
        m=self.layer.update(w.plant.observe()) if self.count else self.layer.current
        self.count+=1
        t=w.plant.data.time
        if not m.new_sample or abs(m.sample_time_s-t)>1e-10:raise ValueError('VETO_SAMPLE_GRID')
        o,it=self.observer.update(m,d['model'],human_model_version='belief_'+str(d.get('model_sequence','prior')))
        c=d['last_command']
        z=self.monitor.update(sample_timestamp_s=o.sample_timestamp_s,estimated_dq_rad_s=o.as_array()[2:],
          cuff_force_world_n=it.measured_force_world_n,cuff_moment_world_nm=it.measured_moment_world_nm,
          interface_translation_human_m=it.displacement_human_m,interface_velocity_human_m_s=it.velocity_human_m_s,
          interface_rotation_human_rad=it.rotation_error_human_rad,interface_angular_velocity_human_rad_s=it.angular_velocity_human_rad_s,
          command_wrench_world=c.wrench_total_world,robot_joint_torque_command_nm=c.joint_torque_command_nm)
        self.last=(o,it,m,z)
        return self.last

def verify_active(w):
    r=w.applied_commands[w.active_receipt_index]
    if not r['applied'] or r['native_steps']>=20 or r['end_physics_s']!=w.plant.data.time:raise ValueError('EXPIRED')
    if (not np.array_equal(r['command_torque_nm'],w.plant.data.ctrl[w.plant.actuator_ids]) or
        not np.array_equal(r['command_torque_nm'],w.plant.last_joint_torque)):raise ValueError('TORQUE_OWNER')
    return r
def copy_function(fn,**g):
    result=types.FunctionType(fn.__code__,dict(fn.__globals__,**g),fn.__name__,fn.__defaults__)
    result.__kwdefaults__=fn.__kwdefaults__
    return result

class Delayed:
    """Use actual preceding window and exactly two time spans: remaining and next."""
    def __init__(self,m):
        require(0<m<=20,'DELAY')
        self.span=m*.00025
        self.adv=copy_function(P.advance,T=self.span)
        self.poses=copy_function(speed.poses0,T=self.span)
        self.seg=copy_function(P.segment,sweep=copy_function(P.sweep,T=self.span))
    def predict(self,f,d,command):
        x=f.current()
        cur=lab.command(d['last_command'],d['last_command_robot_position_m'])
        nxt=lab.command(command,f.meas.attachment_position_m)
        z=d['monitor'].latest
        require(z.fast_motion_valid and z.sample_timestamp_s==f.t and
                abs(z.fast_alignment_interval_s-.005)<1e-9,'MOTION_ALIGNMENT')
        F,M,info=d['command_response_history'].average(f.t-z.fast_alignment_interval_s,f.t,x.pt)
        baseline=P.Command(None,F,M,x.pt)
        P.ready((x,baseline,cur,nxt))
        # Like the calibrated predictor, evaluate the old applied offset at its source,
        # the currently held wrench at the newly observed robot point.
        y=self.adv(x,baseline,cur,nxt.p)
        mid=P.next_state(y)
        end=P.advance(mid,cur,nxt,nxt.p)
        a=self.poses(x.q,x.v,y[2],y[0])
        b=P.poses(mid.q,mid.v,end[2],end[0])
        g=np.array(list(P.envp.margins(np.vstack((a,b[1:]))).values()))
        return self.seg(x,y,a,g[:,:4].min(1)),P.segment(mid,end,b,g[:,3:].min(1)),info

def signature(cmd):
    data=(cmd.joint_torque_command_nm,cmd.unclipped_joint_torque_nm,cmd.force_total_n,cmd.moment_total_nm)
    require(all(type(x) is np.ndarray and x.dtype==np.float64 and x.shape==(n,) for x,n in zip(data,(6,6,3,3))),'COMMAND_LAYOUT')
    return tuple(x.tobytes() for x in data)
@dataclass(frozen=True)
class Permit:
    parent:int
    source:int
    effect:int
    owner:object
    action:object
    ref:bytes
    fingerprint:tuple
    plan:object
    phase:object
    def check(self,parent,n,cmd,ref,phase):
        q=self.plan
        require(self.parent==parent,'PARENT')
        require(n==self.effect and self.owner.begin<=self.source and self.source+20<=self.owner.end,'EXPIRED')
        require(self.phase is phase and q.lease is self.owner and self.owner.digest==q.s.digest
                and self.ref==ref.tobytes(),'REFERENCE')
        require(self.action is cmd and signature(cmd)==self.fingerprint,'MUTATED')
        require(0<=q.origin<=q.source<=q.begin and 0<=n-self.owner.begin+20*(q.begin-q.source)<400,'AGE')
class Slot:
    def __init__(self):
        self.item=None;self.last=-1;self.revoked=False;self.unknown=False
    def publish(self,p):
        require(not self.revoked and not self.unknown and self.item is None and p.parent>self.last,'SLOT')
        self.item=p
    def take(self,parent,n,cmd,ref,phase):
        require(not self.revoked and not self.unknown and self.item is not None,'REVOKED_OR_EMPTY')
        a=self.item
        a.check(parent,n,cmd,ref,phase)
        self.item=None;self.last=parent;self.unknown=True
        return a
    def confirm(self,parent,index):
        require(not self.revoked and self.unknown and parent==self.last and index==parent+1,'ACK')
        self.unknown=False
    def revoke(self):
        self.revoked=True;self.item=None
def bind_grid(origin):
    def step(k):return origin+20*k
    for module in (lab,upper,planner,service6,study,revised,handoff,policy):
        if hasattr(module,'step'):module.step=step
    return step
def execute_with(hook):
    from kernels import mount,_execute_interval
    return lab.tick42.scoped(mount(_execute_interval,rt._execute_interval.__globals__,check=hook))

def feedback(fn,d,f,plan,ref):
    c=replace(plan.s.candidate,q_waypoint_rad=ref[0],dq_waypoint_rad_s=ref[1])
    old=np.cross
    np.cross=P.accel.cross
    speed.event={}
    try:return fn(d,observation=f.obs,measurement=f.meas,interface=f.it,candidate=c,actuation_enabled=True)
    finally:
        speed.event=None;np.cross=old
"""C1: command availability first, ceil native grid, old command on unsimulated past.

Only actuator fields are staged/restored. No integrated qpos/qvel trajectory is
rewound. The command's real availability timestamp and original source survive.
"""
import hashlib
FIELDS=('last_joint_torque','last_unclipped_joint_torque','last_force','last_moment')
def snapshot(plant):
 return (plant.data.ctrl.copy() if hasattr(plant.data,'ctrl') else None,{n:getattr(plant,n).copy() for n in FIELDS if hasattr(plant,n)})
def restore(plant,state):
 ctrl,fields=state
 if ctrl is not None:plant.data.ctrl[:]=ctrl
 for n,v in fields.items():getattr(plant,n)[:]=v
def completed_predecessor(w):
    # Read-only. NEVER an executable parent. verify_active remains mandatory
    # at every point that could authorize even one more native interval.
    i=w.active_receipt_index;r=w.applied_commands[i];p=w.plant
    require(i==len(w.applied_commands)-1 and r['receipt_index']==i and r['applied']
        and r['native_steps']==20 and w.steps==r.get('effect_step',0)+20
        and r['end_physics_s']==p.data.time and not w.limit_violations and
        np.array_equal(r['command_torque_nm'],p.data.ctrl[p.actuator_ids]) and
        np.array_equal(r['command_torque_nm'],p.last_joint_torque),'INCOMPLETE_PREDECESSOR')
    return r
def true_delta(z,command,prev):
    require(np.array_equal(z.robot_joint_torque_command_nm,command.joint_torque_command_nm)
       and np.array_equal(z.command_wrench_world,command.wrench_total_world),'MONITOR_ACTUATOR')
    if prev is not None:
        dt=z.sample_timestamp_s-prev.sample_timestamp_s
        require(abs(dt-.005)<1e-10 and z.robot_joint_torque_slew_valid and
          np.array_equal(z.robot_joint_torque_slew_nm_s,(z.robot_joint_torque_command_nm-prev.robot_joint_torque_command_nm)/dt)
          and np.array_equal(z.command_wrench_slew_world_per_s,(z.command_wrench_world-prev.command_wrench_world)/dt),
          'SLEW_INTERVAL')
def finite_hold(remaining_s):
    if not math.isfinite(remaining_s) or remaining_s<=0:return 10
    n=math.ceil((remaining_s-1.e-12)/.005)
    # A full static review would land on, or shortly after, the earliest
    # possible transition. Recheck once before that earliest boundary.
    # Both periods respect the 20--30 Hz upper control range.
    return n-1 if 8<=n<=10 else 10
def compare_at(idx,x,y):
    def same(v,z,path):
        if type(v)!=type(z):return False
        if isinstance(v,np.ndarray):
            return v.shape==z.shape and v.dtype==z.dtype and np.array_equal(v,z,equal_nan=True)
        if isinstance(v,(float,np.floating)):
            return v==z or np.isnan(v) and np.isnan(z)
        if v is None or type(v) in (str,int,bool,bytes) or isinstance(v,enum.Enum):return v==z
        if isinstance(v,dict):return list(v)==list(z) and all(same(v[k],z[k],path+'.'+k) for k in v)
        if isinstance(v,(tuple,list)):return len(v)==len(z) and all(same(a,b,path) for a,b in zip(v,z))
        if hasattr(v,'__dict__'):return same(vars(v),vars(z),path)
        return v==z
    for i,(a,b) in enumerate(zip(x,y)):
        if i==3:
            # Command slew history is not a motion estimate. Compare all values
            # participating in prewrite safety and retain the separate slew audit.
            for k in vars(a):
                if 'command' in k or 'torque' in k:continue
                require(same(getattr(a,k),getattr(b,k),k),'EDGE_ESTIMATE_'+str((idx,k)))
        else:
            for k in vars(a):
                require(same(getattr(a,k),getattr(b,k),k),'EDGE_DIFFERENCE_'+str((idx,i,k)))

class JointSensor:
    def __init__(self,main):
        self.main=main
        self.monitor=main.d['monitor']
        self.aux=main.w.veto if 'double' in sys.argv else None
        self.n=0;self.compared=0;self.slew=[]
    def read(self,w):
        t=self.main;d=t.d
        e=t.event
        parent=w.active_receipt_index
        require(t.m==20 and not t.engine.active and t.w is w and w.steps==t.txn.step+20
             and w.applied_commands[parent]['native_steps']==20 and parent==e['parent']==t.txn.parent
             and t.trace_size==w.steps-t.start and w.steps==t.ready_at and t.buffer is not None
             and t.slot.item is not None and not t.slot.unknown and w.active and not w.limit_violations,'SENSOR_EDGE')
        if self.aux:self.aux.read(w)
        # Uses the same w.capture and the same estimator as every other real observation.
        # The monitor sees the torque that actually covered [s,s+20).
        w.capture()
        m,g,o,it=t.latest
        z=self.monitor.latest
        require(m.new_sample and m is d['measurement_layer'].current and g is d['model'] and
            o.sample_timestamp_s==z.sample_timestamp_s==m.sample_time_s==w.plant.data.time and
            z.fast_motion_valid and o.human_model_version==str(lab.belief.sequence) and t.solved_at!=w.steps and
            np.array_equal(d['last_command'].joint_torque_command_nm,w.plant.last_joint_torque),'SENSOR_STREAM')
        self.last=replace(o,human_model_version=('belief_'+str(lab.belief.sequence))),it,m,z
        t.solved_at=w.steps
        e.update(sampled_ns=w.samples[-1]['source_capture_ns'],sampled_parent=parent)
        self.n+=1
        if self.aux:
            compare_at(self.n,self.last,self.aux.last)
            self.compared+=1
            self.slew.append(dict(k=t.f.k,fields=[k for k in vars(z) if 'command' in k or 'torque' in k]))
        return self.last
