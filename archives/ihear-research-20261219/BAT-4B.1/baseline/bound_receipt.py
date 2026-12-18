"""One pre-install identity check for both control phases. No additional
authorization layer. Capture the same source observation and planned reference
passed to the frozen computation; never substitute the later veto observation.
"""
from receipted import *
def vec(a,n):
    require(type(a) is np.ndarray and a.dtype==np.float64 and a.shape==(n,),'RECEIPT_VECTOR')
    return a.tobytes()
def bind(r,o,q,v):
    require(r['supervisor_mode']=='TRACK' and r['source_sample_time_s']==o.sample_timestamp_s and
            r['validation_model_version']==str(o.human_model_version) and
            vec(r['validation_state'],4)==vec(o.as_array(),4),'RECEIPT_MODEL')
    require(vec(r['validation_reference_q_rad'],2)==vec(q,2) and
          vec(r['validation_reference_dq_rad_s'],2)==vec(v,2),'RECEIPT_REFERENCE')

class PrefixIdentity:
    native_ref=None
    @contextmanager
    def install(self):
        with super().install():
            raw=rt._execute_interval
            def call(d,**kw):
                if not kw['actuation_enabled']:return raw(d,**kw)
                require(self.native_ref is None,'NESTED_PREFIX')
                c=kw['candidate']
                self.native_ref=(kw['observation'],c.q_waypoint_rad,c.dq_waypoint_rad_s)
                try:return raw(d,**kw)
                finally:self.native_ref=None
            with patch.object(rt,'_execute_interval',call):yield
    def apply(self,w,c,write,commit,r,kw):
        require(self.native_ref is not None,'NO_SOURCE_CANDIDATE')
        bind(r,*self.native_ref)
        return super().apply(w,c,write,commit,r,kw)
    def stage(self,c,e,i,D,w):
        try:return super().stage(c,e,i,D,w)
        finally:
            if self.resources.tx.rc==5:self.unconfirmed=True

class TaskIdentity:
    def enforce(self,c,apply,*,source_sample_time_s,commit=None,prepared=None,**kw):
        bind(prepared,self.f.obs,self.ref[0],self.ref[1])
        return super().enforce(c,apply,source_sample_time_s=source_sample_time_s,commit=commit,prepared=prepared,**kw)
    def preload(self,c):
        try:return super().preload(c)
        finally:
            if self.resources.tx.rc==5:
                self.slot.revoke()
                self.slot.unknown=True

class Accounted(TaskIdentity,Certified):pass
class Confirmed(PrefixIdentity,Accepted):pass
if __name__=='__main__':recorded(Accounted,Confirmed)
