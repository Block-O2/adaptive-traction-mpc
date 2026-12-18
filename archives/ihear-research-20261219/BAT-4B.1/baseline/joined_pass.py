"""Do not rebuild an unchanged kinematics stage between adjacent native steps."""
from forward import *
@contextmanager
def intra_span():
    # Maintain a separate control without this substitution.
    with reuse_kinematics():
        old=span.generate
        def gen():
            code=old()
            code=once(code,'extern "C" void execute_span(Span* a){',
                   (out/'native_joined.cpp').read_text()+'\nextern "C" void execute_span(Span* a){')
            code=once(code,'d->eq_active[w->weld]=0;mj_step1(m,d);',
                      'd->eq_active[w->weld]=0;if(!begin_interval(m,d,i)){a->result=-48;return;}')
            return code
        with patch.object(span,'generate',gen):yield
class ProbeJoin:
    def save(self):
        super().save()
        if not hasattr(self,'nativeinfo'):return
        lib=self.resources.lib
        fn=lib.joined_stats;fn.argtypes=[ctypes.c_int];fn.restype=ctypes.c_longlong
        same,verified,full=map(fn,range(3))
        store('joined.json',dict(reuse=same,checked=verified,unchanged=full,done=self.counted_steps(),world=self.w.steps))
        require(same+full==self.counted_steps() and (not self.nativeinfo['mirror'] or same==verified),'PHYSICAL_LINK')
class SinglePass(ProbeJoin,Refresh):pass
class SingleLoadPass(ProbeJoin,RefreshLoad):pass
def once_integrated(cls=LeanEntry,front=SinglePass,exposed=SingleLoadPass,prepare=identity_setup):
    with intra_span():experiment(cls,front,exposed,prepare)
if __name__=='__main__':once_integrated()
