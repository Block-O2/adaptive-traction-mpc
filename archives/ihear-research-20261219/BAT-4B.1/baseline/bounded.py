"""Bound waiting with a shorter HOLD lease selected from *measured* dwell.
Never assumes future continuation, never grants longer than the received owner.
"""
from staged import *
import math
def finite_hold(remaining_s):
    if not math.isfinite(remaining_s) or remaining_s<=0:return 10
    n=math.ceil((remaining_s-1.e-12)/.005)
    # A full static review would land on, or shortly after, the earliest
    # possible transition. Recheck once before that earliest boundary.
    # Both periods respect the 20--30 Hz upper control range.
    return n-1 if 8<=n<=10 else 10
class Bounded(Staged):
    def activate(self,j,p,phase,f):
        q=super().activate(j,p,phase,f)
        if q.kind=='rest' and phase is q.phase is upper.HOLD:
            remaining=lab.spec.hold_duration_s-self.clock.st.hold_elapsed_s
            h=finite_hold(remaining)
            if h<10:
                require(self.up.p is q and self.step(f.k+h)<q.lease.end and self.up.job is None
                       and q.begin==f.k and self.slot.item is None,'LEASE_AT_REVIEW')
                prev=q.lease
                q=replace(q,lease=replace(q.lease,end=self.step(f.k+h)))
                self.sealed=revised.version(q)
                self.up.p=q
                self.provenance[-1].update(duration=h,actual_dwell=self.clock.st.hold_elapsed_s,
                         old_end=prev.end,new_end=q.lease.end)
        return q
if __name__=='__main__':reuse_trial(Bounded)
