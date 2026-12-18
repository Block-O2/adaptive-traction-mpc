"""Check the existing A5 digest cache using exact object/limb snapshots.
All supported objects keep live references. Unsupported types take the old route.
"""
from steady import *
import sysconfig,subprocess,importlib.util
E=speed.er
original=speed.digest6
fallback=speed.digest0.fget
def build():
    # A tuple of two row forms is already used by A5. The sole new form
    # guards the two private Python ints of fractions.Fraction.
    template=Path('../BAT-3C.6/guard6.cpp').read_text()
    f=template.replace('guard6','guardpoly')
    fragment="""
        }else if(len==4){
            PyObject* obj=PyTuple_GET_ITEM(row,0);
            if ((PyObject*)Py_TYPE(obj)!=PyTuple_GET_ITEM(row,1))return false;
            static PyObject *num=PyUnicode_InternFromString("_numerator");
            static PyObject *den=PyUnicode_InternFromString("_denominator");
            if(!num||!den)return false;
            PyObject *a=PyObject_GetAttr(obj,num);
            if(!a)return false;
            const bool ok=a==PyTuple_GET_ITEM(row,2);
            Py_DECREF(a);
            if(!ok)return false;
            PyObject *b=PyObject_GetAttr(obj,den);
            if(!b)return false;
            const bool same=b==PyTuple_GET_ITEM(row,3);
            Py_DECREF(b);
            if(!same)return false;
"""
    src=out/'guardpoly.cpp'
    src.write_text(once(f,'        }else if(len==5){',fragment+'        }else if(len==5){'))
    path=out/('guardpoly'+sysconfig.get_config_var('EXT_SUFFIX'))
    flags=['g++','-std=c++17','-fPIC','-O3','-ffp-contract=off','-fno-fast-math','-fno-associative-math','-shared',
       '-I'+sysconfig.get_path('include'),'-I'+np.get_include(),str(src),'-o',str(path)]
    subprocess.run(flags,check=True)
    spec=importlib.util.spec_from_file_location('guardpoly',path)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    assert mod.same(()) and not mod.same((None,))
    store('guardpoly_build.json',dict(flags=flags,source=hashlib.sha256(src.read_bytes()).hexdigest(),
         binary=hashlib.sha256(path.read_bytes()).hexdigest(),version=subprocess.check_output(['g++','--version'],text=True)))
    (out/'schedule_source.txt').write_text(inspect.getsource(E.ExactSchedule)+inspect.getsource(E.PolynomialSchedule))
    return mod.same
def snapshot_schedule(s):
    if type(s) is not E.ExactSchedule or type(s.plan) is not E.ExactPlan or type(s.plan.pieces) is not tuple:return
    if type(s.version) is not str or type(s.endpoint_native_steps) not in (int,type(None)):return
    if type(s.candidate.phase.value) not in (int,str):return
    group=[s,s.coordinates,s.candidate,s.candidate.phase,s.plan]
    if not all(hasattr(x,'__dict__') for x in group):return
    arrays=[]
    for a in (s.coordinates.start,s.coordinates.goal):
        if type(a) is not np.ndarray or a.dtype!=np.float64 or not a.flags.c_contiguous or a.dtype.metadata:return
        arrays.append((a,a.dtype,a.shape,a.flags.num,a.tobytes()))
    fractions=[]
    for p in s.plan.pieces:
        if type(p) not in (E.Piece,E.ExactPiece) or type(p.coefficients) is not tuple:return
        if type(p.duration) not in (int,float,np.float64):return
        group.append(p)
        limbs=[getattr(p,'exact_duration',None)]
        for c in p.coefficients:
            if type(c) is not tuple:return
            limbs.extend(c)
        for value in limbs:
            if value is None:continue
            if type(value) is not Fraction or type(value.numerator) is not int or type(value.denominator) is not int:return
            fractions.append((value,Fraction,value.numerator,value.denominator))
    # Dictionaries must own their wrapped fields. Descriptor-only models
    # cannot be certified by the A5 layout guard.
    for x,attrs in [(s,('plan','coordinates','candidate','endpoint_native_steps','version')),
                    (s.plan,('pieces',)),(s.candidate,('phase',)),(s.candidate.phase,('_value_',)),
                    (s.coordinates,('start','goal'))]:
        if not all(k in vars(x) for k in attrs):return
    for p in s.plan.pieces:
        if 'coefficients' not in vars(p) or 'duration' not in vars(p):return
        if type(p) is E.ExactPiece and 'exact_duration' not in vars(p):return
    return tuple([(x,type(x),tuple(y for kv in vars(x).items() for y in kv)) for x in group]+arrays+fractions)

class Guarded:
    def __init__(self,check):
        self.same=build();self.bank={};self.check=check
        self.count=self.hits=self.other=0
        self.samples={}
    def read(self,s):
        self.count+=1
        k=id(s);v=self.bank.get(k)
        if v is not None and v[0] is s and self.same(v[1]):
            self.hits+=1
            return v[2]
        graph=snapshot_schedule(s)
        d=fallback(s)
        if graph is not None and self.same(graph):
            if len(self.bank)>=4:self.bank.clear()
            self.bank[k]=(s,graph,d)
        else:self.other+=1
        return d
    def digest(self,s):
        v=self.read(s)
        if self.check:
            require(v==original(s)==fallback(s),'POLY_DIGEST')
            t=len(s.plan.pieces),s.candidate.phase.value
            t=t+(id(s) in self.bank,)
            if t not in self.samples:self.samples[t]=s
        return v
    def tests(self):
        # Use distinct deserialized objects. Never touch any active object,
        # not even a shared Fraction limb or the active Enum.
        result=[]
        for kind,v in self.samples.items():
            for name in ['coordinate','duration','fraction','domain','endpoint','version','goal']:
                s=pickle.loads(pickle.dumps(v,5))
                p=s.plan.pieces[0]
                if name=='domain' and not getattr(p,'exact_duration',None):continue
                if name in ('goal','coordinate'):
                    attr='start' if name=='coordinate' else 'goal'
                    object.__setattr__(s.coordinates,attr,getattr(s.coordinates,attr).copy())
                d=self.read(s)
                seal=self.bank[id(s)][1] if id(s) in self.bank else None
                if not seal and name=='coordinate':
                    store('fallback_'+str(len(result))+'.json',dict(kind=kind,duration=str(type(p.duration)),
                          endpoint=str(type(s.endpoint_native_steps)),limbs=[str(type(z)) for c in p.coefficients for z in c],
                          exact=str(type(getattr(p,'exact_duration',None))),coords=list(vars(s.coordinates)),vars=list(vars(p))))
                if name=='coordinate':s.coordinates.start[0]+=1e-5
                if name=='goal':s.coordinates.goal[1]+=1e-5
                if name=='duration':object.__setattr__(p,'duration',float(p.duration)+.05)
                if name=='endpoint':object.__setattr__(s,'endpoint_native_steps',int(s.endpoint_native_steps or 0)+1)
                if name=='version':object.__setattr__(s,'version',s.version+'x')
                if name in ('fraction','domain'):
                    f=p.coefficients[0][0] if name=='fraction' else p.exact_duration
                    if type(f) is not Fraction:
                        require(not seal,'UNSUPPORTED_LIMB')
                        nextrow=(f+1,)+p.coefficients[0][1:]
                        object.__setattr__(p,'coefficients',(nextrow,)+p.coefficients[1:])
                    else:object.__setattr__(f,'_numerator',f.numerator+1)
                mismatch=seal is None or not self.same(seal)
                require(mismatch and d!=self.read(s) and self.read(s)==fallback(s),'MISSED_POLY_MUTATION')
                result.append(dict(name=name,kind=kind,guarded=seal is not None,changed=True,matched_original=True))
        table('poly_tests.csv',result)
    def save(self):
        store('guardpoly.json',dict(calls=self.count,hits=self.hits,unsupported=self.other,checked=self.check))
        if self.check:
            self.tests()
            self.bench()
    def bench(self):
        records=[]
        for kind,s in self.samples.items():
            for j in range(100):
                for tag,f in ([('A5',original),('exact_guard',self.read)][::1 if j%2 else -1]):
                    start=cpu()
                    for _ in range(20):f(s)
                    records.append(dict(j=j,kind=kind,version=tag,ns_each=(cpu()-start)/20,warmup=j<10))
        table('guardpoly_bench.csv',records)
def poly(cls=Steady,front=Early,setup=None,hook=None):
    instance=None
    # Patch private main process only, after worker startup.
    def prepare(r):
        nonlocal instance
        instance=Guarded('oracle' in sys.argv)
        cb=instance.digest
        speed.digest6=cb
        speed.extra=[(m,n,property(cb) if m is E.ExactSchedule and n=='digest' else x) for m,n,x in old]
        if setup:setup(r)
    old=speed.extra
    try:run(cls,front,prepare,hook)
    finally:
        speed.extra=old;speed.digest6=original
        if instance:instance.save()
if __name__=='__main__':poly()
