"""One plant, one session, one monotonic epoch. Only simulation, never deploy."""
from front_writer import *
from contextlib import ExitStack
base_apply=W.apply
class Joined(Bounded):
    def __init__(self,loc,r):
        super().__init__(loc,r)
        self.front=front=r.front
        require(front.E==self.w.epoch_ns and self.w is front.w and self.actual is front.p
                and front.entered and not front.unconfirmed and front.buffer is None,'PREFIX_HANDOVER')
        self.epoch=front.E+self.start*H
        self.absolute=True
        self.timebase='UNINTERRUPTED_ORIGINAL_STARTUP_EPOCH'
        self.sample_release=front.e['start']
        self.handoff_actual=front.e['handoff_ns']
        self.delay0=front.e['source_ns']-self.epoch
        if self.paced:
            require(self.delay0>=0 and self.w.samples[-1]['source_capture_ns']==front.e['source_ns'],'GLOBAL_CAUSALITY')
        if front.failed is not None:
            require(not self.strict,'ADVANCE_AFTER_PREFIX_FAILURE')
            self.shadow=True
    def run(self,proc,ticks):
        try:return super().run(proc,ticks)
        finally:self.front.collect()
    def save(self):
        super().save()
        store('session.json',dict(from_startup=True,global_epoch=self.front.E,task_grid=self.epoch,task_origin=self.start,
          handoff=self.handoff_actual,actual_source=self.front.e['source_ns'],native_delta=self.m,first_phase_failure=self.front.failed,
          first_task_failure=self.failed,final_step=self.w.steps,task_world=self.status,ended_ns=now()))
def configure(cls,front,r):
    r.front=front
    def enter(loc):
        w=front.w
        if getattr(front,'pending_refused',False):
            require(not w.active and not front.engine.active and front.buffer is None and not front.unconfirmed,
                'BAD_REJECTION')
            store('blocked.json',dict(status='DENIED_BEFORE_TASK',n=w.steps,last_id=w.active_receipt_index,
              actual=loc['runtime']['active_recovery_result'],submitted=False,task_started=False))
            raise Miss('DENIED_BEFORE_TASK')
        front.entered=True;front.length=w.steps
        front.e['handoff_ns']=now()
        # Rebind the one port on the same plant and retain the actual parent.
        require(not front.engine.active and front.issued==front.joined,'FRONT_NOT_JOINED')
        if not getattr(r,"retain_lane",False):front.engine.close()
        w.apply=types.MethodType(base_apply,w)
        process(loc,r,cls)
    return enter
def joint(cls=Joined,pre=FrontC1,configure_task=None,custom=None):
    m=int(sys.argv[1]);ticks=int(sys.argv[2]);mode=sys.argv[5]
    with patch.object(pr,'inside_plan',make_map),patch.object(rest7,'dispatch',planned):
        initial=static()
        # Fork, compile, allocate and preload before the original constructor
        # establishes a clock. No operator has a sample or plan at this point.
        r=prime(m,ticks,False)
        try:
            r.entry_bundle=initial;r.apply=direct_apply(m)
            setup_grid(r);configure_reuse(r)
            if configure_task:configure_task(r)
            front=pre(m,mode,r.lib)
            if custom:custom(front)
            front.run(configure(cls,front,r))
        finally:r.proc.close()
if __name__=='__main__':joint()
