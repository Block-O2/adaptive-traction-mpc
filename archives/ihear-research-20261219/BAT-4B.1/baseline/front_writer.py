"""Single simulated writer from the cold epoch. Precise distinction between the
C1b available actuator image, additional veto and the actual owner swap."""
from front5 import *
def completed_predecessor(w):
    # Read-only. NEVER an executable parent. verify_active remains mandatory
    # at every point that could authorize even one more native interval.
    i=w.active_receipt_index;r=w.applied_commands[i];p=w.plant
    require(i==len(w.applied_commands)-1 and r['receipt_index']==i and r['applied']
        and r['native_steps']==20 and w.steps==r.get('effect_step',0)+20
        and r['end_physics_s']==p.data.time and not w.limit_violations and
        np.array_equal(r['command_torque_nm'],p.data.ctrl[p.actuator_ids]) and
        np.array_equal(r['command_torque_nm'],p.last_joint_torque),'INCOMPLETE_PREDECESSOR')
    return r
class FrontC1(Front5):
    def boot(self,w,runtime):
        super().boot(w,runtime)
        self.buffer=None;self.unconfirmed=False
        self.motion_dropped=False
    def prepare(self,w,c,source):
        e=self.e;i=e['s'];prev=e['old']
        e.update(ready_ns=now(),ready_cpu=cpu(),stage=w.phase_records[-1]['phase'])
        if self.engine.active:
            require(w.steps==i and w.active_receipt_index==prev and self.view.data.time==source,'PREFIX_UNALIGNED')
            if hasattr(self,"offer"):self.offer(w,c,source)
            ParallelFront.finish(self)
            tail=getattr(self,'sync_before',0)
            if tail:
                e['inline_from']=w.steps
                e['inline_at']=now()
                self.integrate(tail)
        else:
            require(w.steps==i and self.p.data.time==source and prev==w.active_receipt_index,'PREFIX_UNALIGNED')
            self.integrate(self.m-self.reserve_steps)
        outstanding=self.reserve_steps
        if e.get('offered_ns') and getattr(self,'native_tail',False):
            outstanding-=self.resources.tx.applied_tail
        require(0<=outstanding<=self.reserve_steps and not self.unconfirmed and not self.engine.active and self.buffer is None and
            w.active and w.steps==i+self.m-outstanding and w.active_receipt_index==prev and not w.limit_violations,'PREFIX_BUSY')
        verify=verify_active if outstanding else completed_predecessor
        old=verify(w)
        require(old['native_steps']==((self.m if not prev else 20)-outstanding) and e['source_ns']==w.source_ns(source),'ARM_PARENT')
        d=w.runtime;req=d.get('plan_to_activate');D=e['deadline']
        if req:
            e.update(plan_source=req.sensor_capture_ns,plan=req.request_id)
            if self.pace and D-req.sensor_capture_ns>=100000000:self.reject('PLAN_AGE_EXPIRED')
        self.stage(c,e,i,D,w)
        A=e['available_ns']
        require(type(A) is int and e['writer_ns']<=A<=e['restore_ns'],'RAW_C1B_CLOCK')
        require(verify(w) is old,'PREFIX_RESTORE')
        if outstanding:self.integrate(outstanding)
        e.update(parent_end=int(self.clock[w.steps-1,2]),arrived_ns=now())
        require(old['native_steps']==(self.m if not prev else 20) and w.steps==i+self.m,'PREFIX_COVERAGE')
        if hasattr(self,'sample_parent'):self.sample_parent(w,old)
        interlock=getattr(self,'entry_interlock',None)
        if interlock and e.get('terminal_pending'):
            interlock(w,c,w.runtime['last_command'])
            require(not self.unconfirmed and w.active and not w.limit_violations and self.buffer and
                  w.active_receipt_index==prev and not d.get('stage1g_owner_revoked') and
                  signature(c)==self.buffer[1],'AFTER_INTERLOCK')
        r=native_prepare(w,c,source_sample_time_s=source)
        r.update(effect_step=w.steps,source_step=i,parent=prev,stage_begin=e['writer_ns'],staged_at_ns=A)
        e.update(prepared_ns=now())
        if self.strict:
            r['prepared_at_ns']=r.pop('effective_activation_ns')
            r.update(effective_activation_ns=D,apply_ns=A,actual_command_available_ns=A,
              conservative_activation_ns=D,availability_target_step=w.steps,quantization_delay_ns=e['quantization_ns'],
              host_write_minus_effective_grid_ns=A-D,clock_version='C1b_CAUSAL_CEIL_GRID_WRITE_ONCE')
        return r
    def stage(self,c,e,i,D,w):
        p=self.p;prior=snapshot(p)
        e.update(prewrite_ns=now(),stage_step=w.steps)
        if self.pace:
            until(D-H+1)
            if now()>D:self.reject('NO_NATIVE_WRITE_WINDOW')
        e['writer_ns']=now()
        try:
            p.apply_executable_command(c)
            A=now();e['available_ns']=A
            self.buffer=(c,signature(c),snapshot(p))
            require(np.array_equal(c.joint_torque_command_nm,self.buffer[2][0][p.actuator_ids]),'PRELOAD_MISMATCH')
            if self.pace:
                n,q=ceil_grid(self.E,A,w.steps)
                e.update(target=n,quantization_ns=q)
                if n!=i+self.m or not 0<=q<=H:self.reject('NO_CONTINUOUS_COVERAGE')
        finally:
            restore(p,prior);e['restore_ns']=now()
    def apply(self,w,c,write,commit,r,kw):
        e=self.e;d=w.runtime;prev=d['last_command']
        require(not self.engine.active and self.buffer and not self.unconfirmed and w.active and not w.limit_violations
              and w.active_receipt_index==e['old']==r['parent'] and r is w.applied_commands[-1] and
              not r['applied'] and r['effect_step']==w.steps and r['source_capture_ns']==e['source_ns'] and
              w.steps==e['s']+self.m and not d.get('stage1g_owner_revoked') and
              self.buffer[0] is c and signature(c)==self.buffer[1] and
              np.array_equal(r['command_torque_nm'],c.joint_torque_command_nm) and
              e['available_ns']<=e['restore_ns']<=self.clock[w.steps-1,1]<=e['parent_end'],'PREFIX_FINAL')
        if self.strict:
            require(0<=e['deadline']-e['available_ns']<=H and
                  now()-e.get('plan_source',e['source_ns'])<100000000 and
                  e['deadline']-e['source_ns']<=100000000,'EXPIRED_BEFORE_COMMIT')
        if e.get('terminal_pending'):
            require(e['parent_end']<=e['veto_ns']<=e['prepared_ns'] and c is self.buffer[0],'EDGE_COMMIT')
        self.unconfirmed=True
        e['permitted_ns']=now()
        restore(self.p,self.buffer[2]);self.buffer=None
        e['installed_ns']=now()
        require(np.array_equal(c.joint_torque_command_nm,self.p.data.ctrl[self.p.actuator_ids]),'NOT_INSTALLED')
        if not self.strict:
            r.update(apply_ns=e['installed_ns'],conservative_activation_ns=e['installed_ns'],host_write_minus_effective_grid_ns=0)
        r.update(applied=True,owner_commit_host_ns=now(),installed_ns=e['installed_ns'],permit_ns=e['permitted_ns'],
            sensor_age_at_apply_ms=1000*(self.p.data.time-r['source_sample_time_s']),
            host_sensor_age_at_apply_ms_profile=(r['apply_ns']-r['source_capture_ns'])/1e6)
        w.active_receipt_index=r['receipt_index']
        if commit:commit(r)
        require(w.active_receipt_index==e['old']+1 and d['last_command'] is c and
                d['command_response_history'].rows[-1]['receipt_index']==w.active_receipt_index,'PREFIX_COMMIT')
        self.unconfirmed=False
        r['return_ns']=now()
        e.update(ack_ns=now(),active=w.active_receipt_index)
        if self.pace and e['ack_ns']>e['deadline']:e['internal_ack_late_ns']=e['ack_ns']-e['deadline']
        if e['stage']!='COMMISSIONING' and 'veto_ns' not in e:
            if self.pace:until(e['deadline'])
            if not hasattr(w,'veto'):w.veto=Boundary(w)
            self.read_veto(w.veto,w,prev)
            e['veto_ns']=now()
        return r
    def save(self):
        if hasattr(self,'unconfirmed'):
            store('front_writer.json',dict(unknown=self.unconfirmed,unused_staged=self.buffer is not None,physical_lane='one',
                          activation_setting='actual C1b availability; final interlock before first simulation step'))
        super().save()
if __name__=='__main__':
    a=FrontC1(int(sys.argv[1]),sys.argv[2],build_span())
    a.run()
