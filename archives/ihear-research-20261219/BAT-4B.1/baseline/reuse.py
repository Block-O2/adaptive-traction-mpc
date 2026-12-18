"""Equal-work reduction. No change of phase, solve, sensor, filter, torque or release law."""
import prepared as pr
from prepared import *
import contextlib,tier3
from fractions import Fraction
import tier4
original_tool=rt._execute_interval.__globals__['tool_increment_certificate']
def shape(t):
    return (type(t),t.translation.dtype.str,t.rotation.dtype.str,t.translation.shape,t.rotation.shape,
           t.translation.tobytes(),t.rotation.tobytes())
def make_map(s,rest=False):
    # Only the process-local, non-solving section uses prepared A5 calls.
    require(guard6.same(pr.guard),'WORKER_CONFIG')
    buf=[]
    speed.enable(4)
    try:
        for k in range(1 if rest else 10):
            j=lab.jet(speed.rational_states(s,k*20*.00025))
            c=replace(s.candidate,q_waypoint_rad=j[0],dq_waypoint_rad_s=j[1])
            m=pr.mapper.prepare(c)
            t=m.execution_target.robot_cuff_target.world_from_cuff
            cert=original_tool(t,t,count=2)
            buf.append((j.tobytes(),pickle.dumps((m,cert),5)))
        return s.digest,pr.mapper_id,tuple(buf)
    finally:speed.enable(0)

def correction():
    # Derive from the exact same batched 7-pose kernel. If the adjustment
    # didn't change *any* bits, reuse the identical deterministic inverse call.
    src=inspect.getsource(tier3.batched)
    old="    ns=dict(orig_correction.__globals__)"
    src=src.replace(old,"""    key='(model.inverse_dynamics(q,dq,adjusted)-model.inverse_dynamics(q,dq,a))'
    assert new.count(key)==1
    new=new.replace(key,"difference(model,q,dq,adjusted,a)")
    ns=dict(orig_correction.__globals__,difference=difference)""")
    ns=dict(tier3.batched.__globals__,difference=difference)
    exec(src,ns)
    return ns['batched']()
def difference(model,q,dq,b,a):
    u=model.inverse_dynamics(q,dq,b)
    return u-(u if b.dtype==a.dtype and b.shape==a.shape and b.tobytes()==a.tobytes() else model.inverse_dynamics(q,dq,a))
def guard_core():
    # Only array construction changes. All 4 ROM samples, all 5 margins, and
    # both wrench checks remain, before the irreversible actuator handoff.
    fn=P.ScientificGuard.write
    code=textwrap.dedent(inspect.getsource(fn))
    i=code.index('np.r_[qs.ravel()')
    j=code.index(']).all()',i)+1
    code=code[:i]+"np.concatenate((qs.ravel(),end_v,a,measured,predicted,torque,tuple(gaps.values())))"+code[j:]
    code=code.replace('q, v = np.split(obs.as_array(), 2)','z = obs.as_array();q,v=z[:2],z[2:]')
    code=code.replace('np.r_[interface.measured_force_world_n, interface.measured_moment_world_nm]','np.concatenate((interface.measured_force_world_n,interface.measured_moment_world_nm))')
    code=code.replace('np.r_[force-old_force, moment-old_moment]','np.concatenate((force-old_force,moment-old_moment))')
    code=code.replace('np.vstack((q, poses, end_q))','np.concatenate((q[None,:],poses,end_q[None,:]))')
    code=code.replace('float(np.min(z))','float(z.min())')
    ns=dict(fn.__globals__)
    exec(compile(code,'<same prewrite guard>','exec'),ns)
    return ns['write']
class Reuse(Prepared):
    def __init__(self,loc,r):
        super().__init__(loc,r)
        self.execute.__wrapped__.__globals__['tool_increment_certificate']=self.tool
        self.tools=0
        self.guard.write=types.MethodType(r.check_guard,self.guard)
        self.history_query=self.d['command_response_history'].average
        self.d['command_response_history'].average=self.response
        self.weighted=None;self.hits=0
        tier3.sleeve=r.correction
        self.speed_computed=0
    def tool(self,a,b,*,count):
        require(count==2 and a is b and self.pose==shape(a),'POSE_CHANGED')
        self.tools+=1
        if self.checkmap:require(compatible(original_tool(a,b,count=2),self.cert),'POSE_PROOF')
        return self.cert
    def prepared_map(self,c):
        s=self.plan.s;digest,sig,data=self.map_bundle
        require(digest==s.digest and sig==pr.mapper_id and len(data)==(1 if self.plan.kind=='rest' else 10),'MAP_OWNER')
        k=self.f.k-self.plan.begin
        require(0<=k<10,'MAP_FORK')
        key,value=data[0 if len(data)==1 else k]
        require(key==self.ref.tobytes() and self.plan.valid(self.f.k),'MAP_REFERENCE')
        m,self.cert=pickle.loads(value)
        self.pose=shape(m.execution_target.robot_cuff_target.world_from_cuff)
        require(compatible(c,m.candidate),'MAP_INPUT')
        self.readmaps+=1
        if self.checkmap:
            local=self.original_prepare(c)
            require(compatible(local,m),'MAP_CONTENT_DIFFERENT')
            self.exact_maps+=1
        return replace(m,candidate=c)
    def response(self,a,b,p):
        h=self.d['command_response_history']
        # Fingerprint all rows that can intersect the causal 5 ms window.
        j=len(h.rows)-1
        while j>0 and h.rows[j]['time_s']>a:j-=1
        key=(self.f.k,a,b,p.shape,p.dtype,p.tobytes(),len(h.rows),
             tuple((x['receipt_index'],x['time_s'],x['point'].tobytes(),x['force'].tobytes(),x['moment'].tobytes()) for x in h.rows[j:]))
        if self.weighted is not None and key==self.weighted[0]:
            self.hits+=1
            u,v,doc=self.weighted[1:]
            if self.checkmap:
                x,y,q=self.history_query(a,b,p)
                require(compatible(doc,q) and compatible(u,x) and compatible(v,y),'WEIGHTED_MISMATCH')
            return u.copy(),v.copy(),doc
        x,y,q=self.history_query(a,b,p)
        self.weighted=(key,x.copy(),y.copy(),q)
        return x,y,q
    def save(self):
        super().save()
        store('reuse.json',dict(geometry=self.tools,weighted=self.hits))
def configure_reuse(r):
    r.check_guard=guard_core()
    r.correction=correction()
def reuse_trial(cls=Reuse,custom=None):
    def extra(r):
        configure_reuse(r)
        if custom:custom(r)
    with patch.object(pr,'inside_plan',make_map):prepared_trial(cls,extra)
if __name__=='__main__':reuse_trial()
