"""Prefix only. Preserve exact rationals, no I/O in a sampling transaction.
Never substitute a measured sample. Guarded against a change in the upstream
constructor. This is not used for the BAT task schedule.
"""
from integrated import *
import boot, math, pickle, json
import original_exact_sampler as orig
Q=orig.native.QuinticHumanWaypointSchedule
V=rt._run_dev_a_active_recovery.__globals__['validate_activation']
A=V.__globals__
S=A['AdaptiveMechanicsScreenV22']
key=A['clearance_geometry_signature']

def once(src,a,b):
    if src.count(a)!=1:raise ValueError(a)
    return src.replace(a,b)

def vector(sample):
    return np.concatenate((sample.q_rad,sample.dq_rad_s,sample.ddq_rad_s2))

def exactjet(s,t,ref):
    if not np.isfinite(t) or t<0 or np.all(s.coefficients[:,1:]==0):
        return ref(s,t)
    q0,v0,q1,v1,T=s.start_q_rad,s.start_dq_rad_s,s.candidate.q_waypoint_rad,s.candidate.dq_waypoint_rad_s,s.duration_s
    if not np.array_equal(orig.native._quintic_coefficients(q0,v0,q1,v1,T),s.coefficients):
        return ref(s,t)
    # Initial and terminal accelerations of this constructor are zero.
    h,k=float(T).as_integer_ratio()
    r,p=float(min(t,T)).as_integer_ratio()
    a,b=r*k,p*h
    g=math.gcd(a,b);a//=g;b//=g
    rows=[np.empty(2) for _ in range(3)]
    for j in (0,1):
        ratios=[float(x[j]).as_integer_ratio() for x in (q0,v0,q1,v1)]
        common=max(y for x,y in ratios)
        x,u,y,v=(x*(common//d) for x,d in ratios)
        x*=k;y*=k;u*=h;v*=h
        d=y-x-u;e=v-u
        f=i=l=0;power=1
        for c in (6*d-3*e,-15*d+7*e,10*d-4*e,0,u,x):
            l=l*a+2*i*b
            i=i*a+f*b
            f=f*a+c*power
            power*=b
        den=common*(power//b)
        rows[0][j]=f/(den*k);rows[1][j]=i/(den*h);rows[2][j]=(l*k)/(den*h*h)
    return orig.native.ScheduledHumanReferenceSample(*rows)

def seal(x):return hashlib.sha256(pickle.dumps(x,protocol=5)).digest()

def source_key(b,c,s,screen):
    return (type(screen),seal(b),seal(c),seal(s),seal(screen))

class Paper:
    def __init__(self):self.pending=[]
    def write_text(self,text):
        self.pending.append(text)
        return len(text)
    def save(self):
        if self.pending:
            assert len(self.pending)==1
            (out/'identifier_off.json').write_text(self.pending[0])
class Cold(FrontC1):
    check=False
    def prepare_cold(self):
        self.paper=Paper()
        self.reuses=[];self.matches=0
        self.atom=None
    def adapt(self,src,g):
        a=src.index('        recovery_config_path = ')
        b=src.index('        if recovery_config["schema"]',a)
        path=Path(g['__file__']).resolve().parents[3]/'configs'/'full3d_adaptive_integration_v1'/'dev_a_recovery_v1.json'
        g['cold_json']=path.read_text(encoding='utf-8')
        src=src[:a]+'        recovery_config = json.loads(cold_json)\n'+src[b:]
        (out/'frozen_recovery.json').write_text(g['cold_json'])
        return src
    def activate(self,**kw):
        s=kw['schedule'];b=kw['belief'];c=s.candidate
        a=self.atom
        if a is None or a[0]!=source_key(b,c,s,S()):
            return V(**kw)
        class Certificate:
            def evaluate(_,other,cand,sched):
                require(other is b and cand is c and sched is s,'RECOVERY_STATIC')
                return pickle.loads(a[1])
        # Execute the original complete activation check. Only its one, pure
        # mechanics screen may be replaced under full equality. Ordinary dynamic
        # checks and geometric certification remain unchanged.
        if getattr(s,'safe_escape',None) is not None:return V(**kw)
        fn=types.FunctionType(V.__code__,dict(A,AdaptiveMechanicsScreenV22=Certificate))
        fn.__kwdefaults__=V.__kwdefaults__
        value=fn(**kw)
        if self.check:
            reference=V(**kw)
            require(rt._jsonable(value)==rt._jsonable(reference),'MECHANICS_ORACLE')
        self.reuses.append(dict(label=c.label,compared=self.check,valid=value['feasible'],digest=a[0][3].hex()))
        return value
    @contextmanager
    def install(self):
        self.prepare_cold()
        ref=Q.sample
        ev=S.evaluate
        handoff=boot.archived_handoff
        def sample(schedule,t):
            value=exactjet(schedule,t,ref)
            if self.check:require(np.array_equal(vector(value),vector(ref(schedule,t))),'EXACT_HERMITE')
            self.matches+=1
            return value
        def screen(o,b,c,s):
            result=ev(o,b,c,s)
            self.atom=(source_key(b,c,s,o),pickle.dumps(result,protocol=5))
            return result
        def delay(case,name):return handoff(case,self.paper)
        try:
            with patch.object(boot,'prefix_adapter',self.adapt),patch.object(boot,'archived_handoff',delay),super().install():
                with patch.object(Q,'sample',sample),patch.object(S,'evaluate',screen),patch.object(rt,'validate_activation',self.activate):
                    yield
        finally:
            self.paper.save()
            store('reuse_prefix.json',dict(exact_samples=self.matches,static=self.reuses,
                  sampler=str(ref),compared=self.check))
if __name__=='__main__':
    a=Cold(int(sys.argv[1]),sys.argv[2],build_span())
    a.check=len(sys.argv)>3 and sys.argv[3]=='check'
    a.run()
