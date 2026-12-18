"""Use the existing A5 primitives on additional same-shape array calls.
Only private compiler globals and the isolated CR12 numeric helper are touched.
All unsupported values and all nonidentical range endpoints take the old path.
"""
from pace_guard import *
import tier4,dataclasses,math
class Pair:
    def __init__(self,audit):self.count=0;self.audit=audit
    def __getitem__(self,z):
        if (type(z) is tuple and len(z)==2 and type(z[0]) is np.ndarray and type(z[1]) is np.ndarray and
            z[0].ndim==z[1].ndim==1 and z[0].dtype==z[1].dtype==np.float64):
            self.count+=1
            res=np.concatenate(z)
            if self.audit:require(compatible(res,np.r_[z]),'PAIR')
            return res
        return np.r_[z]
class SmallArrays:
    def __init__(self,audit=False):
        self.__dict__.update(vars(np))
        self.r_=Pair(audit);self.audit=audit;self.hits=0
        self.cross=P.accel.cross;self.allclose=self.match
    def match(self,x,y,*a,**kw):
        # All other tolerances, masks, infinities, NaNs, shapes and
        # nonmatching commands stay with the registered NumPy predicate.
        if (not a and kw=={'rtol':0,'atol':1.e-10} and type(x) is np.ndarray and type(y) is np.ndarray
            and x.dtype==y.dtype==np.float64 and x.shape==y.shape==(6,)
            and x.tobytes()==y.tobytes() and np.isfinite(x).all()):
            self.hits+=1
            if self.audit:require(np.allclose(x,y,*a,**kw),'TORQUE_DECISION')
            return True
        return np.allclose(x,y,*a,**kw)
def data_copy(m):
    # Same flat measurement. Fall back for any added, nested or optional fields.
    if dataclasses.is_dataclass(m):
        row={}
        for name,value in vars(m).items():
            if type(value) is np.ndarray and not value.dtype.hasobject:
                row[name]=value.copy(order='K')
            elif type(value) in (float,int,str,bool,type(None)):row[name]=value
            else:return dataclasses.asdict(m)
        if row.keys()==m.__dataclass_fields__.keys():return row
    return dataclasses.asdict(m)
def prepare_tight(r):
    identity_setup(r)
    r.ops=SmallArrays('oracle' in sys.argv)
    r.arm.__wrapped__.__globals__['np']=r.ops
    r.check_guard.__globals__['np']=r.ops
    r.boundary_calls=0;r.verified=0
    # Private delegates for the _current_ boundary. No earlier measurement is reused.
    def convert(m):
        result=data_copy(m)
        if r.ops.audit:
            require(compatible(result,dataclasses.asdict(m)),'BOUNDARY_COPY')
            r.verified+=1
        r.boundary_calls+=1
        return result
    r.fresh=fn_with_globals(rt._capture_boundary,np=r.ops,asdict=convert)
    import traction_mpc_stage5.cr12_plant as cp
    import traction_mpc_stage5.plant as pt
    import traction_mpc_stage5.full3d_adaptive_integration_v1.fast_plant as fast
    for name,module in (('plant5',pt),('cr12',cp),('fastplant',fast)):
        (out/(name+'.txt')).write_text(inspect.getsource(module))
class Mappings:
    def adapt(self,src,g):
        g['_capture_boundary']=self.resources.fresh
        return super().adapt(src,g)
    def save(self):
        super().save()
        r=self.resources
        store('shape.json',dict(matches=r.ops.hits,pairs=r.ops.r_.count,copies=r.boundary_calls,
            audit=r.ops.audit,actually_compared=r.verified,limits=r.torque_hits))
class DenseFront(Mappings,SinglePass):pass
class Tight(LeanEntry):pass

@contextmanager
def symmetric_limit():
    typ=tier4.robot
    original=typ.torque_limits_nm
    hits=[0]
    def get(self):
        a=self.model.actuator_ctrlrange[self.actuator_ids]
        if a.shape==(6,2) and a.dtype==np.float64 and (a[:,0]==-a[:,1]).all() and np.isfinite(a).all():
            ret=a[:,1].copy()
            if 'oracle' in sys.argv:require(compatible(ret,original.fget(self)),'LIMITS')
            hits[0]+=1
            return ret
        return original.fget(self)
    with patch.object(typ,'torque_limits_nm',property(get)):yield hits
def fast_trial(cls=Tight,front=DenseFront,setup=prepare_tight):
    with symmetric_limit() as hits:
        def configure(r):
            r.torque_hits=hits
            setup(r)
        with wait_at_writer():once_integrated(cls,front,prepare=configure)
if __name__=='__main__':fast_trial()
