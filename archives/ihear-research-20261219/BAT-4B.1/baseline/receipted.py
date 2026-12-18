"""Bind the host receipt to the actual sensor, proposal, offer, write,
interlock and ACK. No inference of a timestamp and no change to saved trials.
The destination remains the original simulator's one receipt per command.
"""
from pulse import *

def witness(w,cmd,r,e,strict,task):
    if task:
        ready=e['candidate_ns'];deadline=e['deadline_ns']
    else:
        ready=e['ready_ns'];deadline=e['deadline']
    creation=r['command_ready_ns']
    require(r is w.applied_commands[-1] and not r['applied'] and r['attempt_ns']==creation and
            w.active_receipt_index==r['parent']==r['receipt_index']-1 and
            r['command_torque_nm'].tobytes()==cmd.joint_torque_command_nm.tobytes()
            and w.steps==r['effect_step']==r['source_step']+20
            and r['validation_model_version'] and 'reference_version' not in r,
            'PROVENANCE')
    source=r['source_capture_ns']
    actual=e['available_ns'];offer=e['offered_ns']
    require(source==e['source_ns'] and source<=ready<=offer<=e['writer_ns']<=actual==r['staged_at_ns']
             and actual<=e['restore_ns']<=creation<=now(),'PROVENANCE_CLOCK')
    if strict:
        require(actual==r['apply_ns'] and r['actual_command_available_ns']==actual and
            0<=deadline-actual<=250000 and r['effective_activation_ns']==deadline
            and deadline==w.epoch_ns+w.steps*250000 and deadline-source<=100000000,
            'PROVENANCE_NATIVE_GRID')
    q,v=r['validation_reference_q_rad'],r['validation_reference_dq_rad_s']
    require(q.shape==v.shape==(2,) and q.dtype==v.dtype==np.float64,'REFERENCE_SHAPE')
    # Same SHA-256 bytes as BAT-3C.9/data/causal_clock.txt. Read the actual
    # original arrays at the interlock, before activation. Both old fields from
    # ScientificPhysicsSession.prepare_apply are simply allocation time.
    ref=hashlib.sha256(q.tobytes()+v.tobytes()).hexdigest()
    r.update(command_ready_ns=ready,attempt_ns=e['writer_ns'],offered_ns=offer,
         receipt_allocated_ns=creation,receipt_allocator_attempt_ns=r['attempt_ns'],
         command_id=r['receipt_index'],stage_step=e['stage_step'],model_version=w.runtime.get('model_sequence'),
         reference_version=ref,write_path='C1b' if strict else 'measured_scientific')
    return ref

def pinned(w,r,ref,ack):
    require(r['applied'] and r['receipt_index']==w.active_receipt_index==r['session_response_receipt_index'] and
            r['owner_commit_host_ns']<=ack and r['reference_version']==ref and 'ack_ns' not in r,'RECEIPT_OWNER')
    r['ack_ns']=ack

class Binding:
    def apply(self,w,c,write,commit,r,kw):
        ref=witness(w,c,r,self.e,self.strict,False)
        value=super().apply(w,c,write,commit,r,kw)
        pinned(w,r,ref,self.e['ack_ns'])
        return value
class Accepted(Binding,PulseFront):pass
class Attest:
    def enforce(self,command,apply,*,source_sample_time_s,commit=None,prepared=None,**kw):
        require(self.slot.item is not None and not self.slot.unknown and not self.slot.revoked,'BINDING_BEFORE_SIGNATURE')
        self.commit_key=witness(self.w,command,prepared,self.event,self.strict,True)
        return super().enforce(command,apply,source_sample_time_s=source_sample_time_s,
                            commit=commit,prepared=prepared,**kw)
    def confirm_after_history(self):
        super().confirm_after_history()
        pinned(self.w,self.w.applied_commands[-1],self.commit_key,self.event['ack_ns'])
class Certified(Attest,SameTask):pass
def recorded(cls=Certified,front=Accepted,setup=share_robot):
    with coalesce(),packet_scope():slack_run(cls,front,setup)
if __name__=='__main__':recorded()
