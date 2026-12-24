"""Only perturbations. No fixture revoke, close, recovery action or simulated brake."""
from common import copy, replace, sys, patch, np, now, require, out, json, store
from controller import simulate
from task import Task
from prefix import Front
import task as staged
expected={'before_write':'BEFORE_WRITE','lost_ack':'LOST_ACK','partial':'PARTIAL_INSTALL',
          'wrong_parent':'BAD_RECEIPT','restore':'ROLLBACK_UNCERTAIN','late_revoke':'VERSION',
          'last_veto':'VETO','tau_change':'MUTATED',
          'wrong_ack':'ACK','stale':'EXPIRED','geometry':'VERSION','republish':'SLOT'}
def fail(reason):raise RuntimeError(reason)
class Exercise(Task):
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
# Direct cause names change when a stronger precondition rejects earlier.
expected.update(wrong_parent='PROVENANCE',bad_reference='RECEIPT_REFERENCE',
                bad_model='RECEIPT_MODEL',bad_effect='PROVENANCE',altered_offer='PORT_FIELDS',
                before_write='INJECTED_BEFORE_INSTALL',restore='PORT_RESTORE_OR_MUTATION')
class NewCases(Exercise):
    def preload(self,c):
        # Port is idle and the physical parent has completed. An injection
        # cannot affect native integration before the boundary.
        if self.f.k==self.on_call:
            self.deny_saved_tau=self.actual.data.ctrl.copy()
            if self.fire('altered_offer'):
                packet=self.resources.tx
                packet.output[0]=np.nextafter(packet.output[0],np.inf)
            if self.fire('restore'):
                # Observe a negative acknowledgement from the real port API.
                self.resources.tx.rc=5
        return super().preload(c)
    def output(self,c):
        if self.fire('before_write'):fail('INJECTED_BEFORE_INSTALL')
        return super().output(c)
    def enforce(self,c,apply,**kw):
        rec=kw['prepared']
        if self.fire('bad_reference'):
            bad=rec['validation_reference_q_rad'].copy()
            bad[0]=np.nextafter(bad[0],np.inf)
            rec['validation_reference_q_rad']=bad
        if self.fire('bad_model'):rec['validation_model_version']='incorrect'
        if self.fire('bad_effect'):rec['effect_step']-=20
        return super().enforce(c,apply,**kw)

expected.update(entry_interrupt='INTERRUPTED_AT_TASK_ENTRY',prefix_interrupt='INTERRUPTED_AT_EPOCH',
                double_close='DOUBLE_CLOSE_PROBE',first_error='LOST_ACK')

sensor_cases=dict(stale_encoder='ROBOT_ENCODER_NOT_FRESH',bad_cuff='CUFF_MEASUREMENT_INVALID',
                  cuff_limit='EXTERNAL_REALIZED_CUFF_LOAD_LIMIT',overspeed='CR12_VELOCITY_LIMIT')
expected.update(sensor_cases)

class Injection(NewCases):
    def health(self,f):
        if f.k==self.on_call and self.cause in sensor_cases:
            self.parent=self.w.active_receipt_index
            # Mutate a private copy, never the recorded observation.
            from types import SimpleNamespace
            from copy import copy as clone
            f=SimpleNamespace(meas=clone(f.meas),cuff=clone(f.cuff),t=f.t)
            if self.fire('stale_encoder'):object.__setattr__(f.meas,'control_velocity_sample_time_s',f.t-.005)
            if self.fire('bad_cuff'):object.__setattr__(f.cuff,'cuff_force_vector_n',np.full(3,np.nan))
            if self.fire('cuff_limit'):object.__setattr__(f.cuff,'cuff_moment_vector_nm',np.full(3,1e6))
            if self.fire('overspeed'):object.__setattr__(f.meas,'control_robot_dq_rad_s',np.full(6,1e6))
        super().health(f)

    def __init__(self,loc,r):
        super().__init__(loc,r)
        if self.cause=='entry_interrupt':raise KeyboardInterrupt(expected[self.cause])
    def preload(self,c):
        if self.fire('double_close'):
            self.parent=self.w.active_receipt_index
            fail(expected['double_close'])
        super().preload(c)
        if self.fire('first_error'):self.slot.confirm=lambda *args:fail('LOST_ACK')
    def save(self):
        super().save()
        if self.cause=='first_error':fail('SECONDARY_SAVE_ERROR')

class Interrupt(Front):
    def after_sample(self,w):
        super().after_sample(w)
        if sys.argv[6]=='prefix_interrupt':raise KeyboardInterrupt(expected[sys.argv[6]])

if __name__=='__main__':
    import lifecycle
    cause=sys.argv[6]
    instance=[]
    class Repeat(lifecycle.Run):
        def close(self):
            super().close()
            before=self.audit()
            super().close()
            after=self.audit()
            require(before==after,'NON_IDEMPOTENT')
            instance.append(self)
    import controller
    controller.Run=Repeat
    try:simulate(Injection,Interrupt)
    except (RuntimeError,KeyboardInterrupt,ValueError) as error:
        if str(error)!=expected[cause]:raise
        owner,=instance
        evidence=owner.audit()
        if owner.first is not error:raise AssertionError('FIRST_LOST')
        f=evidence['first']
        assert f['message']==str(error) and f['step']+f['issued']==evidence['step']==evidence['native_rows']
        assert not any(evidence[k] for k in ('slot','active','buffer','extra_threads'))
        assert all(evidence[k] for k in ('closed','lane_closed','reaped','executor_closed','maintenance','persisted'))
        assert evidence['fd']==-1
        assert evidence['unknown']==(cause in ('lost_ack','wrong_ack','partial','restore','first_error'))
        if cause=='first_error':assert [e['message'] for e in evidence['secondary']]==['SECONDARY_SAVE_ERROR']
        else:assert not evidence['secondary']
        if cause not in ('entry_interrupt','prefix_interrupt'):
            a=owner.task
            assert a.f.k==2 and evidence['denial'] and evidence['revoked']
            assert f['issued']==(19 if cause in sensor_cases else 0)
            assert evidence['step']==a.step(2)+(19 if cause in sensor_cases else 20) and evidence['last_physical']==a.parent and evidence['new_steps']==0
        else:assert f['step']==(40960 if cause=='entry_interrupt' else 0)
        store('validated.json',dict(cause=cause,step=f['step'],unknown=evidence['unknown'],first_preserved=True,repeat_close=True))
        print('NEGATIVE_OK',cause,evidence['step'])
    else:raise AssertionError('FAULT_NOT_RAISED')
