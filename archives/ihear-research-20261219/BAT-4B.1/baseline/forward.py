"""Reuse the two finished forward stages on this mjData only."""
from lean_entry import *
import ctypes
from contextlib import contextmanager

@contextmanager
def reuse_kinematics():
    old=span.generate
    def gen():
        p=old()
        hdr=('#define CHECK_REUSE\n' if 'mirror' in sys.argv else '')+(out/'native_refresh.cpp').read_text()
        p=once(p,'extern "C" void execute_span(Span* a){',hdr+'\nextern "C" void execute_span(Span* a){')
        p=once(p,'        mj_forward(m,d);','        if(!finish_dynamics(m,d)){a->result=-47;return;}')
        return p
    with patch.object(span,'generate',gen):yield
class ReportNative:
    def boot(self,w,d):
        super().boot(w,d)
        m=d['plant'].model
        self.nativeinfo=dict(sensor=m.nsensor,plugin=m.nplugin,geom=m.ngeom,enable=int(m.opt.enableflags),
                     mirror='mirror' in sys.argv,opt_step=m.opt.timestep,integrator=int(m.opt.integrator))
    def counted_steps(self):
        return self.w.steps-sum(x['native_steps'] for x in self.w.applied_commands if x.get('external_owner'))
    def save(self):
        try:super().save()
        finally:
            if hasattr(self,'nativeinfo'):
                lib=self.resources.lib
                fn=lib.refresh_stats;fn.argtypes=[ctypes.c_int];fn.restype=ctypes.c_longlong
                stats=dict(zip(('reuse','fallback','mismatch'),map(fn,range(3))))
                lib.discard_debug_data.argtypes=[]
                lib.discard_debug_data.restype=None
                lib.discard_debug_data()
                store('dynamics.json',dict(**self.nativeinfo,**stats,steps=self.counted_steps(),world=self.w.steps))
                require(stats['reuse']+stats['fallback']==self.counted_steps() and not stats['mismatch'],'DYNAMICS_REFRESH')
class Refresh(ReportNative,Initial):pass
class RefreshLoad(ReportNative,InitialLoad):pass
def forward(cls=LeanEntry,front=Refresh,exposed=RefreshLoad,prepare=identity_setup):
    with reuse_kinematics():experiment(cls,front,exposed,prepare)
if __name__=='__main__':forward()
