"""Simulation-only C1b reversible actuator load while *no* integration can run.
A is the real, reversible write read back from ctrl. The 20th parent step,
terminal veto and actual owner publication are separate, measured events.
No new input can reach mj_step until authorised/acknowledged.
"""
from reuse import *
def adapter():
    n={}
    src=Path('../BAT-3C.9/data/causal_clock.txt').read_text()
    exec(compile(src[:src.index('def apply(')],'<original C1b actuator fields>','exec'),n)
    return n['snapshot'],n['restore']
snapshot,restore=adapter()
class Staged(Reuse):
    reserve_steps=1
    def __init__(self,loc,r):
        super().__init__(loc,r)
        require(self.m>2,'STAGING_PHASE')
        self.buffer=None
        self.once=None
        self.wait_sensor=getattr(r,'wait_sensor',True)
    def begin_motion(self,count):
        if count==self.m and self.w.steps%20==0:count-=self.reserve_steps
        super().begin_motion(count)
    def preload(self,c):
        e=self.event;p=self.actual;w=self.w
        require(w.steps==e['effect']-self.reserve_steps and not self.engine.active and self.buffer is None and
             self.once is not c and self.slot.item and not self.slot.unknown and not self.slot.revoked
             and self.slot.last<w.active_receipt_index and not w.limit_violations and w.active,'STAGE_CONFLICT')
        self.eligibility(self.plan)
        self.slot.item.check(w.active_receipt_index,e['effect'],c,self.ref,self.phase)
        require(verify_active(w)['native_steps']==20-self.reserve_steps and self.bk.pending is not None,'NO_ACTIVE_PARENT_OR_STOP')
        old=snapshot(p)
        e.update(arm_ns=now(),stage_step=w.steps)
        if self.paced:
            if self.due-(self.actual_req or self.epoch)>=100000000:self.issue('PLAN_EXPIRED_AT_GRID')
            until(self.due-H+1)
            if now()>self.due:self.issue('NO_NATIVE_WRITE_WINDOW')
        self.once=c
        e['writer_ns']=now()
        try:
            self.raw_write(c)
            A=now()
            new=snapshot(p)
            e.update(available_ns=A,source_to_available=A-e['source_ns'])
            require(np.array_equal(new[0][p.actuator_ids],c.joint_torque_command_nm),'RAW_WRITE_MISMATCH')
            if self.paced:
                i,q=ceil_grid(self.epoch,A,w.steps-self.origin);i+=self.origin
                e.update(availability_step=i,quantization_ns=q)
                if i!=e['effect'] or not 0<=q<=H:self.issue('QUANTIZATION_OR_COVERAGE')
        finally:
            try:
                restore(p,old)
                e['restore_ns']=now()
            except BaseException:
                self.slot.unknown=True;self.slot.revoke();raise
        require(verify_active(w)['native_steps']==20-self.reserve_steps,'OLD_NOT_RESTORED')
        self.buffer=new
    def arrival(self,c,*,source_sample_time_s):
        w=self.w;e=self.event
        require(self.engine.active and w.steps==self.txn.step and source_sample_time_s==self.f.t,'EXPIRED_SOURCE')
        e['join_ns']=now()
        self.finish_motion()
        tail=getattr(self,'sync_before',0)
        if tail:
            e['inline_from']=w.steps
            e['inline_at']=now()
            self.begin_motion(tail)
            self.finish_motion()
        e['stage_join_ns']=now()
        self.preload(c)
        # Old actuator fields are restored. The already committed parent, not
        # the new candidate, drives the last old interval. No CTRL race.
        if not e.get('closed_parent'):
            self.begin_motion(self.reserve_steps)
            self.finish_motion()
        else:require(e['closed_parent']==self.reserve_steps==1,'MISMATCHED_TAIL')
        e.update(predecessor_ns=now(),parent_end_ns=int(self.native_clocks[self.trace_size-1,2]))
        require(w.steps==e['effect'] and w.applied_commands[-1]['native_steps']==20,'INCOMPLETE')
        if self.paced and self.wait_sensor:until(self.due)
        e['veto_source_ns']=now()
        w.veto.read(w)
        r=native_prepare(w,c,source_sample_time_s=source_sample_time_s)
        r.update(effect_step=w.steps,source_step=w.steps-self.m,parent=w.active_receipt_index,
                 sensor_veto_ns=e['veto_source_ns'],staged_at_ns=e['available_ns'])
        e['veto_read_ns']=now()
        if self.strict:
            r.pop('effective_activation_ns')
            r.update(actual_command_available_ns=e['available_ns'],apply_ns=e['available_ns'],
                availability_target_step=e['availability_step'],effective_activation_ns=self.due,
                quantization_delay_ns=e['quantization_ns'],conservative_activation_ns=self.due,
                host_write_minus_effective_grid_ns=e['available_ns']-self.due,
                clock_version='C1b_CAUSAL_CEIL_GRID_WRITE_ONCE_WITH_FINAL_INTERLOCK')
        return r
    def output(self,c):
        # Called only by ScientificGuard.write after current veto at the
        # simulated edge. The sole actuator port installs the C1b snapshot.
        e=self.event;w=self.w
        e['prewrite_ns']=now()
        require(self.buffer and self.once is c and self.slot.unknown and not self.slot.revoked and
               w.steps==e['effect'] and w.active and not w.limit_violations and not self.engine.active,'NOT_ARMED')
        if self.strict:
            require(0<=self.due-e['available_ns']<=H and (now()-(self.actual_req or self.epoch))<100000000
                  and self.due-e['source_ns']<=100000000,'COMMIT_EXPIRED')
        e['authorized_ns']=now()
        restore(self.actual,self.buffer)
        self.buffer=None
        e['installed_ns']=now()
        require(np.array_equal(c.joint_torque_command_nm,self.actual.data.ctrl[self.actual.actuator_ids]),'ACTUATION_CHECK')
        self.phys_act=c
    def enforce(self,command,apply,*,source_sample_time_s,commit=None,prepared=None,**kw):
        r=prepared;w=self.w;e=self.event
        require(r is w.applied_commands[-1] and r['parent']==w.active_receipt_index==r['receipt_index']-1
            and not r['applied'] and r['effect_step']==w.steps and w.steps%20==self.m%20 and
            0<self.plant.data.time-source_sample_time_s<.1-1.e-12 and
            r['source_capture_ns']==e['source_ns'] and e['available_ns']<=e['parent_end_ns'],'BAD_RECEIPT')
        try:
            apply()
            actual=now()
            r.update(applied=True,owner_commit_host_ns=actual,installed_ns=e['installed_ns'],
                  permit_ns=e['authorized_ns'],sensor_age_at_apply_ms=1000*(float(self.plant.data.time)-source_sample_time_s),
                  host_sensor_age_at_apply_ms_profile=(actual-e['source_ns'])/1e6)
            if not self.strict:
                # Scientific clocks don't purport to be C1b effective timestamps.
                r.update(apply_ns=actual,conservative_activation_ns=actual,host_write_minus_effective_grid_ns=0)
            w.active_receipt_index=r['receipt_index']
            if commit:commit(r)
        except BaseException as error:
            r['exception']=str(error)
            self.slot.revoke();self.buffer=None
            if 'authorized_ns' not in e:
                self.slot.unknown=False;r['cancelled_before_install']=True
            else:
                self.slot.unknown=True;r['unresolved_write']=True
            raise
        finally:r['return_ns']=now()
        return r
    def confirm_after_history(self):
        Scientific.confirm_after_history(self)
        e=self.event
        e['after_target_ns']=e['ack_ns']-self.due
        e['service_start_ns']=e['begin_ns']
        # The user requires separate co-reporting of the old local deadlines.
        # The original C1b contract checks A and forbids integrating until ACK.
        require(e['ack_ns']>=e['installed_ns']>=e['authorized_ns']>=e['veto_source_ns']>=e['parent_end_ns']
                >=e['restore_ns']>=e['available_ns']>=e['writer_ns']>=e['candidate_ns'],'STAGE_ORDER')
    def save(self):
        self.buffer=None
        super().save()
        store('stage.json',dict(semantics='C1b reversible actuator write followed by final simulated pre-step veto',
          enforce=self.strict,wait_sensor=self.wait_sensor,wall_confirm_before_grid_required=False,
          not_hardware_or_gate_c=True))
if __name__=='__main__':reuse_trial(Staged)
