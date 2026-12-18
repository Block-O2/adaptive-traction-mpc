"""Fault injection at true handoff. No force, envelope or success threshold changes.
A stopped simulation is classified only as a denial, never as a physical STOP.
"""
from steady import *
from types import SimpleNamespace
expected={'before_write':'BEFORE_WRITE','lost_ack':'LOST_ACK','partial':'PARTIAL_INSTALL',
          'wrong_parent':'BAD_RECEIPT','restore':'ROLLBACK_UNCERTAIN','late_revoke':'VERSION',
          'last_veto':'VETO','no_stop':'NO_ACTIVE_PARENT_OR_STOP','tau_change':'MUTATED',
          'wrong_ack':'ACK','stale':'EXPIRED','geometry':'VERSION','republish':'SLOT'}
def fail(reason):raise RuntimeError(reason)
class Exercise(Steady):
    def __init__(self,loc,r):
        super().__init__(loc,r)
        self.cause=sys.argv[6];self.on_call=2
        assert self.mode=='science' and self.cause in expected
    def fire(self,label):
        return self.f.k==self.on_call and self.cause==label
    def preload(self,c):
        if self.f.k!=self.on_call:return super().preload(c)
        self.injection_ns=now()
        self.parent=self.w.active_receipt_index
        self.parent_tau=self.actual.data.ctrl.copy()
        if self.fire('before_write'):
            self.raw_write=lambda cmd:fail('BEFORE_WRITE')
        if self.fire('restore'):
            saved=staged.restore
            def disrupted(p,fields):
                saved(p,fields);fail('ROLLBACK_UNCERTAIN')
            with patch.object(staged,'restore',disrupted):
                return super().preload(c)
        if self.fire('stale'):self.slot.item=replace(self.slot.item,effect=self.slot.item.effect-20)
        if self.fire('no_stop'):self.bk.pending=None
        if self.fire('republish'):self.slot.publish(self.slot.item)
        super().preload(c)
        if self.fire('lost_ack'):self.slot.confirm=lambda *args:fail('LOST_ACK')
        if self.fire('wrong_ack'):
            saved=self.slot.confirm
            self.slot.confirm=lambda p,i:saved(p,i+1)
    def enforce(self,cmd,apply,**kw):
        if self.fire('wrong_parent'):kw['prepared']['parent']-=1
        return super().enforce(cmd,apply,**kw)
    def write(self,c):
        if self.fire('last_veto'):self.w.limit_violations.append(dict(reason='INJECTED_LAST_STEP_VETO'))
        if self.fire('late_revoke'):self.d['stage1g_owner_revoked']=True
        if self.fire('tau_change'):
            a=c.joint_torque_command_nm
            a[1]=np.nextafter(a[1],np.inf)
        if self.fire('geometry'):
            # Replace just one geometry root with a distinct equal instance.
            prev=self.bounds.envelope
            object.__setattr__(self.bounds,'envelope',copy.copy(prev))
            try:return super().write(c)
            finally:object.__setattr__(self.bounds,'envelope',prev)
        if self.fire('partial'):
            actual=staged.restore
            def partial(p,b):
                actual(p,b)
                fail('PARTIAL_INSTALL')
            with patch.object(staged,'restore',partial):return super().write(c)
        return super().write(c)
    def run(self,proc,ticks):
        try:super().run(proc,ticks)
        except RuntimeError as e:
            if str(e)!=expected[self.cause] or self.f.k!=self.on_call:raise
            # The running chain would abort on this exception. Do not integrate
            # after the rejection, even when the load may have completed.
            w=self.w
            self.slot.revoke();w.active=False
            n=self.step(self.on_call)+self.m
            attempted=self.cause in ('lost_ack','wrong_ack','partial','restore')
            require(self.slot.unknown==attempted and not self.engine.active and w.steps<=n and
                  len(w.native_states)==w.steps and w.native_states[-1]['command_id']==self.parent and
                  all(0<=row['native_steps']<=20 for row in w.applied_commands) and
                  all(row['native_steps']==0 for row in w.applied_commands[self.parent+1:]),'ADVANCED_OR_UNACCOUNTED')
            if not attempted:require(np.array_equal(self.actual.data.ctrl,self.parent_tau),'ACTUATOR_CHANGED')
            try:self.verify_span(1)
            except (RuntimeError,ValueError) as veto:recheck=str(veto)
            else:fail('RESTARTED')
            self.status='EXPECTED_DENIAL';self.reason=str(e)
            store('negative.json',dict(cause=self.cause,k=self.f.k,point=self.injection_ns,reason=str(e),
              first_forbidden=n,actual_end=w.steps,new_steps=0,revoked=self.slot.revoked,unknown=self.slot.unknown,
              parent=self.parent,active_index=w.active_receipt_index,last_native_id=w.native_states[-1]['command_id'],
              history_last=self.d['command_response_history'].rows[-1]['receipt_index'],
              same_actuator=np.array_equal(self.actual.data.ctrl,self.parent_tau),resume_blocked=recheck,
              event=self.event,stop_claim=False))
        else:fail('NO_DENIAL')
if __name__=='__main__':run(Exercise)
