"""Use the current C1b writer. No downgrade to stale fallback and no advances
on a missing or wrong ACK. Exercise all detectable rejection surfaces.
"""
from receipted import *
from fault import Exercise,expected,fail
import staged
# Direct cause names change when a stronger precondition rejects earlier.
expected.update(wrong_parent='PROVENANCE',no_stop='PORT_SLOT',bad_reference='RECEIPT_REFERENCE',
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
class Inject(NewCases,Certified):pass
class Before(Inject):
    # Stop before activation even if the old receipt checker missed the
    # corruption. No forged receipt is allowed to reach physical installation.
    def write(self,c):
        if self.f.k==self.on_call and self.cause in ('bad_reference','bad_model'):
            r=self.w.applied_commands[-1]
            store('gap_before.json',dict(witnessed=True,authority=False,reached_prewrite=True,
                 corrupted_reference=r['validation_reference_q_rad'],actual_reference=self.ref[0],
                 model=r['validation_model_version'],predecessor=self.w.active_receipt_index,
                 step=self.w.steps,workaround='STOP_FIXTURE_BEFORE_INSTALL'))
            fail('STOP_FIXTURE_BEFORE_INSTALL')
        return super().write(c)
if __name__=='__main__':
    expected[sys.argv[6]]='STOP_FIXTURE_BEFORE_INSTALL'
    assert sys.argv[6] in ('bad_reference','bad_model')
    recorded(Before)
