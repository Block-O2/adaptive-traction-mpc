"""Causal, single-use delayed feedback, simulation only. No plant or historical actuator sources."""
from phased import *
from dataclasses import dataclass,replace
import revised,study,policy,handoff,speed,backup,grid6
P=lab.pred
def require(cond,why):
    if not cond:raise RuntimeError(why)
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
def qualify_slot(permit):
    checks=[]
    parent=permit.parent;n=permit.effect
    ref=np.frombuffer(permit.ref,dtype='d').copy().reshape(3,2)
    for error in ['parent','early','expiry','phase','mutation','republish','revoke','second','wrong_ack','missing_ack','plan','good']:
        g=Slot();g.publish(permit);cmd=permit.action
        try:
            if error=='republish':g.publish(permit)
            if error=='revoke':g.revoke()
            if error=='mutation':cmd=copy.copy(cmd)
            g.take(parent+int(error=='parent'),n+20*(error=='expiry')-int(error=='early'),cmd,
                     ref+1 if error=='plan' else ref,None if error=='phase' else permit.phase)
            if error=='second':g.take(parent,n,cmd,ref,permit.phase)
            if error=='missing_ack':g.revoke();require(not g.unknown,'UNKNOWN')
            g.confirm(parent,parent+1+int(error=='wrong_ack'))
            checks.append(dict(test=error,reason='OK'))
        except RuntimeError as ex:
            g.revoke()
            checks.append(dict(test=error,reason=str(ex),unknown=g.unknown))
    table('slot_tests.csv',checks)
    assert all((c['reason']=='OK')==(c['test']=='good') for c in checks)
def bind_grid(origin):
    def step(k):return origin+20*k
    for module in (lab,upper,rest7,service6,study,revised,handoff,policy,grid6,stream8):
        if hasattr(module,'step'):module.step=step
    return step
def execute_with(hook):
    # Keep the original production computation AND the commit/rollback logic.
    fn=rt._execute_interval;s=textwrap.dedent(inspect.getsource(fn))
    tag='            prepared_receipt = wall.prepare_apply(command, source_sample_time_s=observation.sample_timestamp_s)'
    assert s.count(tag)==1
    s=s.replace(tag,'            check(command, decision.mode, filter_unchanged, torque_unsaturated, actual_target_check)\n'+tag)
    ns=dict(fn.__globals__,check=hook)
    exec(compile('from __future__ import annotations\n'+s,'<frozen feedback with causal admission>','exec'),ns)
    return lab.tick42.scoped(ns[fn.__name__])
def feedback(fn,d,f,plan,ref):
    c=replace(plan.s.candidate,q_waypoint_rad=ref[0],dq_waypoint_rad_s=ref[1])
    old=np.cross
    np.cross=P.accel.cross
    speed.event={}
    try:return fn(d,observation=f.obs,measurement=f.meas,interface=f.it,candidate=c,actuation_enabled=True)
    finally:
        speed.event=None;np.cross=old
