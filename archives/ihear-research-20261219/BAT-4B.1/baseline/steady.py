"""Keep the same native owner and preallocate buffers before t0.
Single tail steps run synchronously after the irrevocable prefix has joined.
No advancement ahead of the actual 250 us release. No thread priority changes.
"""
from compact import *
import span,front_writer,staged,overlap
class Early(Compact):
    def adapt(self,src,g):
        src=super().adapt(src,g)
        r=(out/'recovery_code.txt').read_text()
        a='                settle_since_s = now_s if settle_since_s is None else settle_since_s'
        r=once(r,a,'''                if settle_since_s is None and model_activated:
                    client.preassemble(contract,belief,clearance)
'''+a)
        (out/'recovery_code.txt').write_text(r)
        exec(compile('from __future__ import annotations\n'+r,'<preallocate while settling>','exec'),g)
        return src
    def preassemble(self,h,b,c):
        # Never issue an owner or evaluate a TASK decision in this callback.
        t=now()
        roots=(h.spec,h.human_model,h.cuff_allocator,b,c.shank_contract,c.envelope,c.use_monotonic_certificate,h.position_gain,h.velocity_gain)
        self.resources.sealed_roots=roots,pr.seal(*roots)
        self.e.update(prebuilt_ns=now(),prebuild_cost=now()-t)
    def boot(self,w,runtime):
        super().boot(w,runtime)
        self.rec.fill(0.);self.clock.fill(0)

class Steady(Joined):
    quiet=True
    def begin_motion(self,count):
        if count!=self.reserve_steps:return super().begin_motion(count)
        eng=self.engine;lane=eng.lane
        require(not eng.active and lane is not None,'SPAN_OWNERSHIP')
        eng.lane=None
        try:super().begin_motion(count)
        except BaseException:
            eng.lane=lane
            raise
        self.manual=lane
    def finish_motion(self):
        try:return super().finish_motion()
        finally:
            lane=getattr(self,'manual',None)
            if lane is not None:
                self.engine.lane=lane
                self.manual=None
    def save(self):
        super().save()
        store('handoff_checks.json',dict(same_owner=self.engine is self.front.engine,static=hasattr(self.resources,'sealed_roots'),
                matched_models=bytes(self.engine.watch)==bytes(self.watch.data),extended_spin=self.resources.spin))

def near_deadline(d):
    t=d-now()
    if t>345000:time.sleep((t-260000)/1e9)
    while now()<d:pass

def run(cls=Steady,front=Early,setup=None,hook=None):
    rsrc=None
    def first(r):
        nonlocal rsrc
        rsrc=r;r.spin='spin' in sys.argv
        r.retain_lane=True
        n=r.limit*20+20
        r.native_storage=np.empty((n,65)),np.empty((n,3),np.int64)
        for a in r.native_storage:a.fill(0)
        if setup:setup(r)
    def withfiles(front):
        front.resources=rsrc
        if hook:hook(front)
    base=span.generate
    def exact_release():
        # Local to this trial. One clock test per loop, no change to E, h,
        # monitor or wall release. Stop requesting very short nanosleeps.
        return once(once(base(),'dt>130000','dt>310000'),'q=t-95000','q=t-240000')
    if 'spin' not in sys.argv:
        return compact(cls,front,first,withfiles)
    with patch.object(front_writer,'until',near_deadline),patch.object(staged,'until',near_deadline),patch.object(span,'generate',exact_release):
        compact(cls,front,first,withfiles)
if __name__=='__main__':
    Early.check='check' in sys.argv
    run()
