"""Nonblocking static receipt after the current D5 proposal.
The real, sole actuator lane can load the current command while the caller
inspects a future request. No new queue. No permission to install before veto.
"""
from tight import *
import ctypes as C
lane_fn="""
extern "C" int arm_if_working(Lane* l,Span* a,Port* x){
    std::lock_guard<std::mutex> g(l->mut);
    if(l->quit || l->port || (l->job && l->job!=a))return -1;
    if(l->job){ l->port=x;return 1; }
    return 0;
}
"""
class InWait:
    collect_after_offer=True
    def __init__(self,loc,r):
        super().__init__(loc,r)
        f=r.lib.arm_if_working;f.argtypes=[C.c_void_p]*3;f.restype=C.c_int
        self.try_arm=f;self.loop=0
    def pull(self):
        b=self.engine
        job=self.up.job
        if (not job or job.plan or not b.lane or not b.active or getattr(b,'load',None) is None):return
        k=self.f.k;e=self.event
        require(job.b>k and job.base is self.plan and self.up.proc.pending is job and
                self.w.steps==self.step(k) and self.slot.item and not self.slot.unknown,'RECEIVE_OWNER')
        # Only a nonblocking read. When little time remains and another
        # service is available, leave the packet in the existing socket.
        t=now();slack=self.due-t
        e.update(pull_slack_ns=slack,job_target=job.b)
        if self.paced and slack<1150000 and job.b>k+1:return
        x=b.load
        require(x is self.resources.tx and x.close_parent and self.buffer is None,'SECOND_SLOT')
        state=self.try_arm(b.lane,b.ptr,C.byref(x))
        require(state!=-1,'DUPLICATE_PORT')
        if state==0:
            # Nothing to overlap. Fall back to the same synchronous actor.
            e['finished_before_offer']=True
            return
        b.load=None
        self.loop+=1
        e['submitted_ns']=now()
        ok=self.up.collect(job,now())
        e.update(pulled=ok,collect_end_ns=now())
        require(self.up.job is job and self.up.p is job.base and
                self.slot.item.parent==self.w.active_receipt_index and not self.slot.unknown,'EARLY_OWNER')
        if ok:
            require(job.f.capture<=job.done[0]<=e['collect_end_ns'] and hasattr(job,'sealed_version'),'INVALID_STATIC')
            e['collected_request']=job.idx
    def finish_motion(self):
        # Always join even if a packet was rejected. Never leave a live write
        # unobserved or use it to drive the next step after a rejection.
        try:
            if hasattr(self,'up'):self.pull()
        finally:super().finish_motion()
    def save(self):
        super().save()
        store('gap.json',dict(polls=self.loop,first=self.start,hit=sum(x.get('pulled',False) for x in self.events),
                 prior_or_at_fork=[j['idx'] for j in self.provenance if j['idx'] not in {x.get('collected_request') for x in self.events}]))
class SlackTask(InWait,Tight):pass
class MinSlack(InWait,LeanEntry):pass
@contextmanager
def armed():
    gen=span.generate
    with patch.object(span,'generate',lambda:gen()+lane_fn):yield
def slack_run(cls=SlackTask,front=DenseFront,setup=prepare_tight):
    with armed():
        if 'base_math' in sys.argv:
            with wait_at_writer():once_integrated(MinSlack)
        else:fast_trial(cls,front,setup)
if __name__=='__main__':slack_run()
