"""Fail-stop tests on a single absolute grid. Wall time controls each attempted write.
Uses scientific session plumbing for the physics; not a host qualification harness.
"""
from timed import *
import contextlib
H=250000
class Miss(Exception):pass
def until(deadline):
    left=deadline-now()
    if left>180000:time.sleep((left-120000)/1e9)
    while now()<deadline:pass
def ceil_grid(epoch,A,n):
    target=max(n,(A-epoch+H-1)//H)
    return target,epoch+target*H-A
class Trial:
    def __init__(self,mode,m):
        self.mode=mode;self.m=m;self.rows=[];self.pulses=[];self.E=None;self.n0=0;self.saved=False
    def epoch(self,w,origin,step):
        require(self.E is None,'CLOCK_RESTART')
        self.E=origin;self.n0=step;self.w=w
    def stamp(self,n):return self.E+(n-self.n0)*H
    def fail(self,why):
        self.bad=why
        if self.rows:self.rows[-1].update(rejection=why,denied_ns=now())
        raise Miss(why)
    def before(self,w,s):
        if self.E is None:
            assert self.mode=='boot'
            self.epoch(w,w.epoch_ns,0)
        n=w.steps
        end=n+self.m
        row=dict(k=len(self.rows),step=n,old=w.active_receipt_index,source=s,capture_ns=w.samples[-1]['source_capture_ns'],
               nominal=self.stamp(n),ready_ns=now(),target=end,deadline=self.stamp(end),stage=w.phase_records[-1]['phase'])
        self.rows.append(row)
        if row['capture_ns']<row['nominal']:self.fail('FUTURE_CAPTURE')
        if row['ready_ns']>row['deadline']:self.fail('CONTROL_NOT_READY')
        return row
    @contextlib.contextmanager
    def watch(self):
        orig=W.prepare_apply;apply=W.apply;cap=W.capture;step=W._step
        clock=self
        def capture(w,*,initial=False):
            if clock.E is None and clock.mode=='boot':clock.epoch(w,w.epoch_ns,0)
            if clock.E is not None:until(clock.stamp(w.steps))
            return cap(w,initial=initial)
        def pulse(w):
            if clock.E is None:return step(w)
            n=w.steps;due=clock.stamp(n);until(due);a=now()
            step(w)
            clock.pulses.append((n,w.active_receipt_index,due,a,now()))
        def prepare(w,c,*,source_sample_time_s):
            row=clock.before(w,source_sample_time_s)
            r=orig(w,c,source_sample_time_s=source_sample_time_s)
            row['old_done_ns']=now()
            if row['old_done_ns']>row['deadline']:clock.fail('OLD_AND_SENSOR_LATE')
            return r
        def submit(w,c,write,*,commit=None,prepared=None,**kw):
            row=clock.rows[-1];D=row['deadline']
            def actuate():
                until(D-H+1);a=now();row['write_start_ns']=a
                if a>D:clock.fail('NO_WRITE_WINDOW')
                write();A=now();i,q=ceil_grid(clock.E,A,w.steps-clock.n0);i+=clock.n0
                row.update(available=A,actual_target=i,Q=q)
                if i!=w.steps or not 0<=q<=H:clock.fail('CEIL_GAP_ROLLBACK')
                if D-row['capture_ns']>=100000000:clock.fail('SOURCE_EXPIRY')
            def account(r):
                r.update(actual_command_available_ns=row['available'],quantization_delay_ns=row['Q'],
                     effective_activation_ns=D,conservative_activation_ns=D,availability_target_step=w.steps)
                if commit:commit(r)
            r=apply(w,c,actuate,commit=account,prepared=prepared,**kw)
            row['ack']=now()
            if row['ack']>D:clock.fail('ACK_DEADLINE')
            return r
        with patch.object(W,'capture',capture),patch.object(W,'_step',pulse),patch.object(W,'prepare_apply',prepare),patch.object(W,'apply',submit):
            yield
    def save(self):
        if self.E is None:return
        table('strict.csv',self.rows)
        if self.pulses:np.savetxt(out/'strict_steps.csv',self.pulses,delimiter=',',fmt='%d',header='step,owner,due,start,end',comments='')
        w=self.w
        summary=dict(scope=self.mode,epoch_ns=self.E,origin=self.n0,intervals=len(self.rows),failure=getattr(self,'bad',None),
            steps=w.steps-self.n0,active=w.active_receipt_index,prior=w.applied_commands[w.active_receipt_index])
        store('strict.json',summary)
        print('strict',self.rows[-1:] if self.rows else 'before command',w.steps,self.mode)
def strict_boot(m):
    val=Trial('boot',m)
    try:
        with shifted(m),val.watch():
            start(lambda loc:val.fail('STOP_AT_TASK_FOR_SEPARATE_AUDIT'))
    except Miss as ex:print('HALTED',ex)
    finally:val.save()
if __name__=='__main__':strict_boot(int(sys.argv[1]))
