"""Monotonic TASK release on an actual plant. Prefix obtained in this run.
Separate a strict fail-stop test, an explicitly nonqualifying full diagnostic and
the non-wall-enforced science case. Do not change the clock in any of them.
"""
from lean import *
from clocked import until,ceil_grid,Miss,H
from resource import getrusage,RUSAGE_THREAD
import gc
class OnGrid(Lean):
    def __init__(self,loc,r):
        super().__init__(loc,r)
        self.mode=r.mode
        self.strict=self.mode=='enforce'
        self.paced=self.mode!='science'
        self.epoch=self.w.samples[-1]['source_capture_ns']
        self.absolute=False
        self.origin=self.start
        self.failed=None;self.timebase='ACTUAL_FIRST_TASK_SENSOR_WITH_FRESH_SCIENTIFIC_PREFIX'
        self.orig_cap=self.w.capture
        self.w.capture=self.capture
        self.apply0=self.w.apply
        self.w.apply=self.enforce
        self.shadow=False
        self.job_limits={};self.log=[];self.actual_req=None
        self.sample_release=self.epoch
    def deadline(self,k):
        return self.epoch+(k-self.origin)*H
    def release(self,n):
        return self.deadline(n) if self.paced else 0
    def capture(self,*,initial=False):
        if self.paced:until(self.deadline(self.w.steps))
        self.sample_release=now()
        return self.orig_cap(initial=initial)
    def frame(self,k):
        self.wall_start=now();self.cpu_start=cpu()
        self.stat0=getrusage(RUSAGE_THREAD)
        f=super().frame(k)
        row=self.event;s=self.deadline(self.step(k));t=self.deadline(self.step(k)+self.m)
        row.update(release_ns=s,read_start=self.sample_release,deadline_ns=t,thread_start=self.cpu_start,
                   clock=self.mode,first_diagnostic=self.shadow,measurement_ns=self.w.samples[-1]['host_materialized_ns'])
        if self.paced:require(f.capture>=s,'FUTURE_SENSOR')
        self.due=t
        return f
    def issue(self,why):
        e=self.event
        e['fault']=e.get('fault','')+('|' if 'fault' in e else '')+why
        if self.failed is None:
            self.failed=dict(k=self.f.k,reason=why,step=self.w.steps,at_ns=now(),target_ns=self.due)
        if self.strict:
            raise Miss(why)
        self.shadow=True
    def activate(self,j,p,phase,f):
        # The new Owner may not be used if work is missing at the fork.
        if j.plan is None and self.strict:
            if not self.up.collect(j,now()):self.issue('REVIEW_NOT_RETURNED')
        q=super().activate(j,p,phase,f)
        last=self.provenance[-1]
        self.actual_req=j.f.capture
        self.event['review_ns']=last['static']
        if self.paced and last['static']>self.deadline(self.step(j.b)):
            self.issue('REVIEW_AFTER_SOURCE_GRID')
        return q
    def arrival(self,c,*,source_sample_time_s):
        r=super().arrival(c,source_sample_time_s=source_sample_time_s)
        self.event.update(veto_read_ns=now(),parent_end_ns=int(self.native_clocks[self.trace_size-1,2]))
        if self.strict:
            r['prepared_at_ns']=r.pop('effective_activation_ns')
            r['effective_activation_ns']=None
        return r
    def output(self,c):
        # Writer is only reachable after the existing guard and the complete
        # parent. A is the actual ctrl load, never the start of its staging.
        e=self.event
        e.update(prewrite_ns=now())
        if self.paced:
            t=self.due
            if t-(self.actual_req if self.actual_req is not None else self.epoch)>=100_000_000:
                self.issue('PLAN_EXPIRED_AT_GRID')
            until(t-H+1)
            if now()>t:
                self.issue('NO_NATIVE_WRITE_WINDOW')
        super().output(c)
        if self.paced:
            A=e['available_ns']
            target,q=ceil_grid(self.epoch,A,self.w.steps-self.origin);target+=self.origin
            e.update(availability_step=target,quantization_ns=q,source_to_available=A-e['source_ns'])
            if self.w.steps!=target or not 0<=q<=H:
                self.issue('QUANTIZATION_OR_COVERAGE')
            if self.strict and (self.due-e['source_ns']>=100_000_000 or A>self.due):
                self.issue('COMMAND_EXPIRY')
    def enforce(self,command,apply,*,commit=None,prepared=None,**kwargs):
        def record(r):
            if self.strict:
                e=self.event
                require(e['availability_step']==r['effect_step']==self.w.steps and e['available_ns']<=self.due,'UNQUANTIZED')
                r.update(actual_command_available_ns=e['available_ns'],effective_activation_ns=self.due,
                   conservative_activation_ns=self.due,quantization_delay_ns=e['quantization_ns'],
                   host_write_minus_effective_grid_ns=e['available_ns']-self.due,clock_version='CAUSAL_CEIL_GRID_WRITE_ONCE',
                   availability_target_step=e['availability_step'],owner_commit_host_ns=now(),
                   sensor_age_at_apply_ms=(self.due-r['source_capture_ns'])/1e6)
            if commit:commit(r)
        try:
            return self.apply0(command,apply,commit=record,prepared=prepared,**kwargs)
        except BaseException:
            if (self.slot.unknown and 'writer_ns' not in self.event and prepared.get('failed_write_rolled_back_before_physics')
              and not prepared['applied'] and self.w.active_receipt_index==prepared['parent']):
                self.slot.revoke();self.slot.unknown=False
                self.event['failed_before_write']=True
            raise
    def confirm_after_history(self):
        super().confirm_after_history()
        if self.paced and self.event['ack_ns']>self.due:self.issue('ACK_AFTER_TARGET')
    def ready(self,p,f,phase,ref):
        try:super().ready(p,f,phase,ref)
        finally:
            b=getrusage(RUSAGE_THREAD);a=self.stat0
            self.event.update(frame_end_ns=now(),cpu_until_frame_end=cpu()-self.cpu_start,
                  nvcsw=b.ru_nvcsw-a.ru_nvcsw,nivcsw=b.ru_nivcsw-a.ru_nivcsw,
                  minflt=b.ru_minflt-a.ru_minflt,majflt=b.ru_majflt-a.ru_majflt)
    def run(self,proc,ticks):
        try:super().run(proc,ticks)
        except Miss as error:
            self.status='STRICT_REJECT';self.reason=str(error)
            self.slot.revoke()
            self.w.active=False
            require(self.w.steps<=self.event['effect'] if 'effect' in self.event else self.w.steps<=self.step(self.f.k)+self.m,
                 'ADVANCE_AFTER_REVOKE')
            print(self.failed)
    def save(self):
        super().save()
        store('grid.json',dict(mode=self.mode,timebase=self.timebase,epoch=self.epoch,origin=self.origin,
           global_epoch=self.w.epoch_ns,first_failure=self.failed,after_first_diagnostic=self.shadow,
           claim_full_session=False,stage=self.status,last_step=self.w.steps,unknown=self.slot.unknown,
           revoked=self.slot.revoked,original_clock_ns=self.w.epoch_ns))
def setup_grid(r):
    setup_lean(r)
    r.mode=sys.argv[5]
    require(r.mode in ('science','enforce','diagnostic'),'MODE')
if __name__=='__main__':trial(int(sys.argv[1]),int(sys.argv[2]),cls=OnGrid,setup=setup_grid)
