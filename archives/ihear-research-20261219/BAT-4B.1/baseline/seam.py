"""Single causal handoff between recovery and task. All values are from this run."""
from admission import *
class NoWrite(Exception):pass
class Session:
    def __init__(self,loc,m,probe=False):
        self.loc=loc;self.m=m;self.probe=probe
        self.d=d=loc['runtime'];self.w=w=d['wall_session'];self.plant=d['plant']
        self.start=w.steps;self.step=bind_grid(w.steps);self.first=w.active_receipt_index
        self.pred=Delayed(m);self.slot=Slot();self.sealed=None
        self.prev=None;self.frames=[];self.events=[];self.predictions=[];self.packets=[];self.physical=[]
        self.clock=study.Task();self.clock.st=loc['task_state']
        require(rt.at_goal(loc['spec'],loc['observation'].as_array()[:2],loc['observation'].as_array()[2:],
                        loc['spec'].start_return_target_rad),'RECOVERY_NOT_VALID')
        require(d['active_recovery_result']['succeeded'] and not d['startup_alignment_active'] and
                not d.get('model_transfer') and not d.get('plan_to_activate'),'HANDOFF_PRECONDITION')
        self.guard=g=P.ScientificGuard(loc,self.slot)
        w._step=self.native
        self.plant.apply_executable_command=self.write
        self.raw_write=g.writer
        g.writer=self.output
        self.execute=execute_with(self.admit)
        self.bk=backup.Backup.__new__(backup.Backup)
        def stop():return backup.code.RobotStop(self.plant.attachment_from_cuff.translation,min(loc['spec'].joint_velocity_completion_tolerance_rad_s))
        if hasattr(self,'resources') and hasattr(self.resources,'backup'):
            self.bk.live,self.bk.work=self.resources.backup
            require(np.array_equal(self.bk.live.mount,self.plant.attachment_from_cuff.translation) and
                self.bk.live.low==min(loc['spec'].joint_velocity_completion_tolerance_rad_s) and self.bk.live.initial_q is None,'BACKUP_CONFIG')
        else:
            self.bk.live=stop();self.bk.work=stop().robot
        self.bk.pending=None
        self.phys_act=None
    def frame_observer(self,m):
        return self.d['observer'].update(m,self.d['model'],human_model_version='belief_351')
    def frame(self,k):
        d=self.d;w=self.w
        r=verify_active(w);n=self.step(k)
        require(n==w.steps and r['receipt_index']==self.first+k and r['native_steps']==20-self.m and
                r['effect_step']==n-20+self.m and r['supervisor_mode']=='TRACK' and not self.slot.unknown
                and not self.slot.revoked and d['command_response_history'].rows[-1]['receipt_index']==self.first+k,
                'REAL_PARENT')
        m=d['measurement_layer'].current
        o,it=self.frame_observer(m)
        z=d['monitor'].latest
        require(z.fast_motion_valid and z.human_motion_valid and not d['authority'].evaluate(z).violation
                and z.sample_timestamp_s==m.sample_time_s==self.plant.data.time,'MOTION_AUTHORITY')
        f=lab.Frame(k,o,it,m,z.fast_motion_acceleration_rad_s2,z.human_motion_acceleration_rad_s2,w.samples[-1]['source_capture_ns'])
        require(revised.sample_ok(f,k,self.prev) and f.obs.human_model_version=='belief_351','SAMPLE')
        self.f=f
        self.event=dict(k=k,n=n,parent=r['receipt_index'],s=f.t,source_ns=f.capture,begin_ns=self.begin,observer_ns=now())
        self.events.append(self.event)
        return f
    def entry(self,f):
        p=upper.entry(f)
        require(np.array_equal(lab.jet(p.x(0))[:2].ravel(),self.loc['reference_state']),'INITIAL_REFERENCE')
        self.sealed=revised.version(p)
        return p
    def eligibility(self,p):
        require(revised.version(p)==self.sealed and revised.environment()==revised.ENV and
                self.d['model_sequence']==351 and lab.model_key(self.loc['updater'].snapshot(),self.loc['clearance'])==lab.key
                and not self.d.get('stage1g_owner_revoked') and not self.slot.revoked,'VERSION')
    def prepare_stop(self,f):
        return self.bk.prepare((f.meas,f.meas,f.t,self.loc['config']['cuff_force_limit_n'],self.loc['config']['cuff_moment_limit_nm']),self.txn)
    def ready(self,p,f,phase,ref):
        self.plan=p;self.phase=phase;self.ref=ref;self.txn=Box(step=self.step(f.k),parent=self.w.active_receipt_index)
        self.eligibility(p)
        require(handoff.context(f,p),'STATE')
        if f.k==p.begin:require(handoff.reserve(f.obs.as_array()[2:],f.slow,ref),'ARRIVAL_RESERVE')
        self.event.update(owner=p.lease.request,phase=phase.value,source_plan=p.source,origin=p.origin,kind=p.kind,
                          static_ns=now(),effect=self.step(f.k)+self.m)
        self.prepare_stop(f)
        self.event.update(stop_ns=now(),d5_cpu_start=cpu())
        c,info=feedback(self.execute,self.d,f,p,ref)
        self.event.update(end_ns=now(),end_cpu=cpu())
        require(not self.slot.unknown and self.slot.item is None and self.w.active_receipt_index==self.txn.parent+1 and
            self.d['last_command'] is c and self.w.steps==self.txn.step+20 and self.phys_act is c,'FEEDBACK_ACK')
        r=self.w.applied_commands[-1]
        self.prev=f
        self.bk.pending=None
        self.clock.last=(p,f.k,np.array([r['q_ref_rad'],r['dq_ref_rad_s']]),ref)
        self.frames.append((f,ref,c,info))
    def admit(self,cmd,mode,same,unsat,geom):
        self.event.update(d5_ns=now(),d5_cpu_end=cpu())
        require(mode=='TRACK' and same and unsat and geom and geom['feasible'],'FEEDBACK_OR_GEOMETRY')
        p,f=self.plan,self.f
        y,z,b=self.pred.predict(f,self.d,cmd)
        if f.k==p.begin:require(handoff.reserve(y.v,y.a,self.ref),'PREDICTED_RESERVE')
        self.predictions.append((y,z,b))
        permit=Permit(self.txn.parent,self.txn.step,self.txn.step+self.m,p.lease,cmd,self.ref.tobytes(),signature(cmd),p,self.phase)
        self.slot.publish(permit)
        self.event.update(candidate_ns=now(),candidate_cpu=cpu())
        if self.probe:
            qualify_slot(permit)
            store('m1.json',dict(obs=f.obs.as_array(),phase=self.phase.value,ref=self.ref,predecessor=permit.parent,
                   tau=cmd.joint_torque_command_nm,start=permit.effect,end=permit.effect+20,margins=[y.margins(),z.margins()],average=b))
            raise NoWrite()
    def native(self):
        # Never let a failed write or a stale/duplicate ACK feed the integrator.
        w=self.w;r=verify_active(w)
        require(not self.slot.revoked and r['effect_step']+r['native_steps']==w.steps,'WATCHDOG')
        if r['receipt_index']!=self.first:
            require(not self.slot.unknown and self.guard.fast and self.guard.fast[-1].get('written')
             and r['receipt_index']==self.guard.fast[-1]['predecessor']+1==self.slot.last+1
             and r['start_physics_s']==self.guard.fast[-1]['time']
             and np.array_equal(r['command_torque_nm'],self.guard.fast[-1]['torque'])
             and r['supervisor_mode']=='TRACK','WATCHDOG_ACK')
        self.guard.step()
        self.guard.physical()
    def output(self,c):
        self.event['writer_ns']=now()
        self.raw_write(c)
        self.event['available_ns']=now()
        require(np.array_equal(c.joint_torque_command_nm,self.plant.data.ctrl[self.plant.actuator_ids]),'NOT_LOADED')
        self.phys_act=c
    def write(self,c):
        self.event['final_ns']=now()
        d=self.d;w=self.w;g=self.guard
        self.eligibility(self.plan)
        require(w.active_receipt_index==len(w.applied_commands)-2 and not w.limit_violations,'VETO')
        a=self.slot.take(w.active_receipt_index,w.steps,c,self.ref,self.phase)
        o,it,m,z=w.veto.last
        require(z.fast_motion_valid and z.human_motion_valid and not d['authority'].evaluate(z).violation,'FINAL_AUTHORITY')
        g.current=(o,it,m)
        g.runtime=dict(d,monitor=w.veto.monitor)
        g.write(c)
        self.event['wrote_ns']=now()
    def confirm_after_history(self):
        w=self.w
        if self.slot.unknown:
            r=w.applied_commands[-1]
            require(r['applied'] and w.active_receipt_index==r['receipt_index'] and self.phys_act is self.d['last_command']
                  and r['effect_step']==w.steps and r['native_steps']==0 and self.d['command_response_history'].rows[-1]['receipt_index']==r['receipt_index']
                  and np.array_equal(r['q_ref_rad'],self.ref[0]) and np.array_equal(r['dq_ref_rad_s'],self.ref[1]),'ACK_OR_HISTORY')
            self.slot.confirm(r['parent'],r['receipt_index'])
            r.update(lease_id=self.plan.lease.request,lease_sha=self.plan.s.digest,task_phase=self.phase.value)
            self.event.update(ack_ns=now(),apply_ns=r['apply_ns'],index=r['receipt_index'])
    def install(self):
        w=self.w;before=w.next_control_tick
        def after():
            require(self.slot.unknown,'NO_WRITER')
            self.confirm_after_history()
            before()
        w.next_control_tick=after
def test(loc,m):
    verify_prefix(loc,m);stream8.apply_arm(5)
    a=Session(loc,m,True);a.install()
    try:
        speed.begin_frame()
        a.begin=now();f=a.frame(0);p=a.entry(f);phase=a.clock.read(f,p)
        a.ready(p,f,phase,lab.jet(p.x(0)))
        raise AssertionError('PROBE_WROTE')
    except NoWrite:
        assert a.w.active_receipt_index==a.first and a.w.steps==a.start
        print('SOURCE AND PERMIT TESTED, OUTPUT DISCONNECTED')
    finally:
        speed.end_frame()
        table('latency.csv',a.events)
        stream8.apply_arm(0)
if __name__=='__main__':
    m=int(sys.argv[1])
    with shifted(m):start(lambda loc:test(loc,m))
