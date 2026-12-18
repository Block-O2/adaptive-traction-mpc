"""Cold-start → same physical owner through physical stop, never a replay.
One independent open-ended R2-A.5 instrumented for a bounded observation.
The clock-enforced simulation never relabels same-grid A.5 as a timely write.
"""
from joined_pass import *
from rescue import Rescue,Parking,Trip,brake
from edge_stop import Rejected
import rescue

class Abort(Rescue,LeanEntry):
    def finish_motion(self):
        # The fused last step can complete before the joining Python call
        # extracts the checked image. Do not inspect the buffer too early.
        if self.abort_plan:return super().finish_motion()
        return Steady.finish_motion(self)
    def preload(self,c):
        super().preload(c)
        if self.f.k!=self.on_call:return
        w=self.w
        require(self.resources.cause=='withdraw' and self.buffer is not None and
                completed_predecessor(w)['receipt_index']==self.event['parent']
                and self.once is c and self.slot.item.action is c and not self.engine.active,'CANCEL_STAGED')
        self.buffer=None
        try:Parking.emergency(self,self.resources.cause)
        except Trip:
            self.signal.update(stage_cancelled=True,available_ns=self.event['available_ns'],
               parent_end_ns=int(self.native_clocks[self.trace_size-1,2]))
            raise
class Displaced(SingleLoadPass):
    def offer(self,w,c,source):
        # A non-constant external load needs a change before the last interval.
        # For that one span retain the original 19 + 1 launch.
        self.native_tail=(self.applied is None or self.extra==0.)
        super().offer(w,c,source)
    def sample_parent(self,w,old):
        if self.applied is not None:
            require(self.extra==0 and self.e['closed_parent']==1 and w.steps==self.exposure.t0+20 and
               not self.engine.active and np.array_equal(self.applied,self.p.data.xfrc_applied),'MOMENT_END')
            self.p.data.xfrc_applied[:]=self.saved
            self.applied=None
            self.finished=w.steps
        super().sample_parent(w,old)

def stopping(cls=Abort,front=SinglePass,branch=Displaced,prepare=identity_setup):
    assert sys.argv[5]=='science' and sys.argv[8] in ('withdraw','absent_reply','exposure')
    with private_servo(float(sys.argv[7])),intra_span():
        def loaded(r):
            prepare(r)
            if sys.argv[8]=='exposure':prepare_edge(r)
            else:rescue.prepare(r)
        if sys.argv[8]=='exposure':whole(LeanEntry,branch,loaded)
        else:whole(cls,front,loaded)
if __name__=='__main__':stopping()
