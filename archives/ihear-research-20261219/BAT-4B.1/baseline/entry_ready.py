"""Static initial kinematics only. The residual, first observation, task clock and
prewrite guard remain live. The same compiler and arithmetic as light_policy."""
from port import *
import light_policy as lp
def prepare_station(r):
    S=r.initial.__globals__['stationary']
    f=S.__globals__;fun=f['components']
    assert fun is lp.components
    x=Box(q_rad=upper.start.copy(),dq_rad_s=np.zeros(2),ddq_rad_s2=np.zeros(2))
    hard=upper.lim.acceleration;direction=upper.outph.sign
    span0=abs(upper.go-lab.spec.start_return_target_rad)
    z0=np.zeros((1,2))
    jerk=z0*direction*hard/lp.H
    pts=lp.jets(x,jerk,lp.GAUSS_U*lp.H)
    raw=lp.wrench_batch(upper.mo,*(a.reshape(-1,2) for a in pts))
    shape0=raw.shape
    root=pickle.dumps(upper.mo,5)
    def proof(x,sign,hard,span):
        return lab.jet(x).tobytes(),np.asarray(sign).tobytes(),np.asarray(hard).tobytes(),span.tobytes()
    fixed=proof(x,direction,hard,span0)
    bits=raw.tobytes()
    a=fun(z0,x=x,sign=direction,hard_accel=hard,span=span0,model=upper.mo,residual=np.zeros(6),arm='C3')
    ra,rj,rp=[y.copy() for y in a[2:5]]
    for y in (ra,rj,rp):y.flags.writeable=False
    def parts(z,*,x,sign,hard_accel,span,model,residual,arm):
        require(fixed==proof(x,sign,hard_accel,span)
            and arm=='C3' and model is upper.mo and (r.entry_model_ok(model) if hasattr(r,'entry_model_ok') else pickle.dumps(model,5)==root) and
            z.shape==(1,2) and z.dtype==np.float64 and not np.any(z),'ENTRY_SIGNATURE')
        wrench=(np.frombuffer(bits,dtype=np.float64).reshape(shape0)+residual).reshape(-1,5,6)
        force_mean=np.linalg.norm(wrench[:,:,:3],axis=2)@lp.GAUSS_W
        res=.01*ra+.02*rj-.15*rp+force_mean/200,force_mean,ra,rj,rp,wrench
        if r.oracle:
            o=fun(z,x=x,sign=sign,hard_accel=hard_accel,span=span,model=model,residual=residual,arm=arm)
            require(all(a.shape==b.shape and a.tobytes()==b.tobytes() for a,b in zip(res,o)),'ENTRY_WRENCH_DELTA')
        r.wrench_checks+=1
        return res
    f['components']=parts
    r.wrench_checks=0;r.native_entry=True
    r.compare='oracle' in sys.argv

class BindEarly:
    def preassemble(self,h,b,c):
        super().preassemble(h,b,c)
        r=self.resources
        key=lab.model_key(b,c);r.entry_id=pr.config_id(h)
        def verify(loc,belief):
            require(loc['runtime']['contract'] is h and loc['clearance'] is c and b is belief,'MODEL_IDENTITY')
            z,g=r.sealed_roots
            cur=(h.spec,h.human_model,h.cuff_allocator,b,c.shank_contract,c.envelope,c.use_monotonic_certificate,h.position_gain,h.velocity_gain)
            require(len(z)==len(cur) and all(i is j for i,j in zip(z,cur)) and guard6.same(g),'BOUND_INPUT_CHANGED')
            if r.oracle:require(key==lab.model_key(b,c) and r.entry_id==pr.config_id(h),'ENTRY_ORACLE')
            return key
        r.entry_keys=verify
        self.e.update(ready_keys_ns=now())
    def save(self):
        super().save()
        r=self.resources
        store('entry_checks.json',dict(comparisons=r.oracle,wrench_calls=r.wrench_checks,prebuilt=hasattr(r,'entry_keys'),
                initial_native=r.native_entry))
class EarlyBound(BindEarly,PortFront):pass
class EarlyBoundLoad(BindEarly,PortLoad):pass
if __name__=='__main__':
    if 'exposure' in sys.argv:
        def stage(r):prepare_station(r);prepare_edge(r)
        with private_servo(float(sys.argv[7])):whole(Native,EarlyBoundLoad,stage)
    else:whole(Native,EarlyBound,prepare_station)
