"""Real software fault takeover from startup with one plant, one actuator port.
Scientific time only. The original STOP measure/write/step at t=t_sample
has no causal C1b write window after a real sample taken at that release.
"""
from steady import *
import brake,importlib.util,hashlib
from brake import Trip,Parking
def prepare(r):
    assert r.mode=='science' and sys.argv[8] in ('withdraw','absent_reply')
    r.trigger=int(sys.argv[6]);r.beta=float(sys.argv[7]);r.cause=sys.argv[8]
    r.brake=brake.build(r.beta)
    r.limits=brake.read(brake.support/'D_HANDOFF.json')['all_limits']
    r.static_load=np.asarray(brake.read(brake.support/'trial.json')['load'])
    assert r.backup[0].command.__globals__['STOP_BETA']==r.beta
    (out/'external').mkdir()

class Rescue(Steady):
    check_parent=Parking.check_parent
    external_write=Parking.external_write
    external_step=Parking.external_step
    def __init__(self,loc,r):
        super().__init__(loc,r)
        self.on_call=r.trigger;self.outgoing=[];self.in_hold=False;self.trip=None
        self.physical_id=(self.actual.model._address,self.actual.data._address)
        self.abort_plan=False
    def activate(self,j,p,phase,f):
        if self.resources.cause=='absent_reply' and f.k==self.on_call:
            # Simulate loss at the caller, even if the one worker did reply.
            # Do not use the hidden packet to decide/command after the loss.
            require(self.engine.active and f.k==j.b and not self.slot.item and self.bk.pending is None,'DROP_FORK')
            self.abort_plan=True
            self.event.update(no_return_ns=now(),worker_job=getattr(j,'b'),effect=self.step(f.k)+self.m)
            self.plan=p;self.phase=phase
            self.finish_motion()
            self.begin_motion(1)
            self.finish_motion()
            raise AssertionError('DROPPED_RESULT_USED')
        return super().activate(j,p,phase,f)
    def finish_motion(self):
        super().finish_motion()
        if self.f.k!=self.on_call or self.w.steps!=self.step(self.f.k)+self.m:return
        w=self.w
        if not self.abort_plan:
            require(self.resources.cause=='withdraw' and self.buffer is not None and
                np.array_equal(self.actual.data.ctrl[self.actual.actuator_ids],w.applied_commands[-1]['command_torque_nm']),'CANCEL_STAGED')
            self.buffer=None
            try:Parking.emergency(self,self.resources.cause)
            except Trip:
                self.signal['stage_cancelled']=True
                self.signal['available_ns']=self.event['available_ns']
                raise
        require(not self.slot.unknown and self.buffer is None and self.slot.item is None and w.active,'CANCEL_MISSING')
        self.trip=now()
        self.slot.revoke()
        self.d['stage1g_owner_revoked']=self.resources.cause
        self.signal=dict(cause=self.resources.cause,k=self.f.k,s=self.f.t,e=self.actual.data.time,
             source_capture=self.f.capture,ns=self.trip,before=w.steps,predecessor=w.active_receipt_index,
             model=self.physical_id,stage_cancelled=False,stop_preview=None,detected=self.event['no_return_ns'],
             track_owner=self.plan.lease.request,worker_pending=self.up.job is not None)
        self.external_history=len(self.d['command_response_history'].rows)
        self.external_parent=self.d['command_response_history'].rows[-1]['receipt_index']
        raise Trip(self.resources.cause)
    def stop_now(self):
        # Immediate STOP prior to serialisation / joining the upper worker.
        speed.end_frame()
        w=self.w
        self.deferred_states=self.trace_size+self.front.length
        self.actual.observe=self.saved_observe
        self.d['observer'].update=self.original_update
        self.sensor.read_sensor=self.cuff_backup
        begin=len(w.native_states);j=self.orig_h
        require(not self.engine.active and self.deferred_states==w.steps and begin==0 and
             j==len(self.actual.interface_history) and self.buffer is None,'WORLD_UNAVAILABLE')
        w.apply=self.apply0
        try:Parking.stop(self)
        finally:
            h=self.actual.interface_history
            tail=w.native_states[begin:];del w.native_states[begin:]
            extra=h[j:];del h[j:]
            super().materialize()
            require(len(w.native_states)==self.trace_size,'LAST_UNRESOLVED')
            w.native_states.extend(tail)
            for x in extra:
                if x['time_s']>h[-1]['time_s']+1e-12:h.append(x)
            self.deferred_states=0
    def ready(self,*args):
        try:return super().ready(*args)
        except Trip:
            self.stop_now()
            raise
    def plan_for(self,*args):
        try:return super().plan_for(*args)
        except Trip:
            self.stop_now()
            raise
    def run(self,proc,ticks):
        try:super().run(proc,ticks)
        except Trip:
            h=self.actual.interface_history
            stamp=np.array([a['time_s'] for a in h])
            np.save(out/'interface_time.npy',stamp)
            store('history_integrity.json',dict(initial=self.front.hcount,prior=self.orig_h,steps=self.w.steps,
                  n=len(h),native=len(self.w.native_states),first=float(stamp[0]),last=float(stamp[-1]),
                  nonmonotonic=int(np.count_nonzero(np.diff(stamp)<0))))
            require(len(self.w.native_states)==self.w.steps and len(h)==self.w.steps+self.front.hcount and np.all(np.diff(stamp)>0)
                and self.w.active is False and self.slot.revoked and not self.slot.unknown and not self.engine.active,'HANDOFF_TRACE')
        else:raise RuntimeError('TRIGGER_MISSING')

@contextmanager
def private_servo(beta):
    assert beta in (.8,.9) and backup.code.STOP_BETA==.8
    b=(brake.root/'runtime/robot_stop.py').read_bytes()
    assert b==Path(backup.code.__file__).read_bytes() and b.count(b'STOP_BETA = 0.8')==1
    path=out/'isolated_servo.py'
    path.write_bytes(b.replace(b'STOP_BETA = 0.8',b'STOP_BETA = '+str(beta).encode()))
    spec=importlib.util.spec_from_file_location('isolated_servo',path)
    mod=importlib.util.module_from_spec(spec);sys.modules[spec.name]=mod;spec.loader.exec_module(mod)
    assert mod.STOP_BETA==beta
    store('servo_identity.json',dict(beta=beta,hash=hashlib.sha256(path.read_bytes()).hexdigest(),
         registered=hashlib.sha256(b).hexdigest(),as_released=beta==.8,scope='isolated_software_trial'))
    with patch.object(backup,'code',mod):yield
if __name__=='__main__':
    with private_servo(float(sys.argv[7])):run(Rescue,setup=prepare)
