"""Live independent external STOP. A5 command, thresholds and monitor are frozen.
The emergency signal is injected before a new TRACK can be submitted. No restart.
"""
from lean import *
class Trip(Exception):pass
root=Path('../scratch/engineering_repair_r2_a5').resolve()
support=root.with_name('engineering_repair_r2_bcd')/'evidence/qualified/runs/approach345'
parts=P.ScientificGuard.parts
STOP_BETA=backup.code.STOP_BETA
STAGE5_GEOMETRY=backup.code.STAGE5_GEOMETRY
monotonic_ns=now
def read(p):return json.loads(p.read_bytes())
def build(beta=.8):
    # Reuse A5's observation and veto code and original numeric attribution unchanged.
    # Only bind the current mjData, the sole writer and normal receipt bookkeeping.
    source=root/'loaded_trial.py'
    s=source.read_text()
    a=s.index('    # Batch the exact lowest')
    b=s.index("\n\nif __name__")
    f="""def observe_stop(line,receipt,folder,row,trigger_ns):
    p=line.actual
    d=p.data
    human=p.human
    envelope=line.loc['clearance'].envelope
    limits=line.resources.limits
    static_load=line.resources.static_load
    servo=line.bk.live
    layer=rt.CausalMeasurementLayer(line.sensor.case,p.observe())
    sensor=backup.code.RobotCuffSensor(p,layer.case)
    previous=dict(receipt_index=receipt['receipt_index'],native_steps=receipt['native_steps'],
                  applied_torque_nm=receipt['command_torque_nm'])
    prior_torque=receipt['command_torque_nm'].copy()
    data=np.r_[d.time,p._interface_value.human_wrench_world,d.qpos[p.human_qpos_indices],d.qvel[p.human_dof_indices],d.qacc[p.human_dof_indices]][None]
    archive=str(out)
    n=0
    args=Box(window=5.,tag=out.name)
    assert servo.initial_q is None and servo.low==np.deg2rad(2.) and STOP_BETA==.8
    np.testing.assert_array_equal(servo.mount,p.attachment_from_cuff.translation)
"""+s[a:b]
    def once(a,b):
        nonlocal f
        assert f.count(a)==1,a
        f=f.replace(a,b)
    once('    trigger_ns=monotonic_ns()','    line.check_parent(receipt)')
    once('        m=layer.current if tick==0 else layer.update(p.observe())',
         '''        sensor_begin=trigger_ns if not tick else monotonic_ns()
        m=layer.current if tick==0 else layer.update(p.observe())''')
    once('        p.apply_executable_command(cmd)\n        applied_ns=monotonic_ns()',
         '''        applied_ns=line.external_write(recid,cmd,m,cuff,sensor_begin)''')
    once('            p.step_native()','            line.external_step(recid)')
    once("            beta=STOP_BETA,servo_sha256=hashlib.sha256((root/'runtime/robot_stop.py').read_bytes()).hexdigest(),",
         """            live_handoff=True,signal_host_ns=trigger_ns,model_pointer=p.model._address,data_pointer=d._address,
              beta=STOP_BETA,servo_sha256=hashlib.sha256(Path(backup.code.__file__).read_bytes()).hexdigest(),""")
    assert beta in (.8,.9)
    if beta==.9:once('and STOP_BETA==.8','and STOP_BETA==.9')
    f+='\n    return failure\n'
    (out/'stop_impl.txt').write_text(f)
    ns=dict(globals(),STOP_BETA=beta)
    exec(compile(f,'<R2-A.5 actual takeover>','exec'),ns)
    return ns['observe_stop']
def initialize(r):
    r.trigger=int(sys.argv[5])
    r.cause=sys.argv[6] if len(sys.argv)>6 else 'external'
    r.brake=build()
    r.limits=read(support/'D_HANDOFF.json')['all_limits']
    r.static_load=np.asarray(read(support/'trial.json')['load'])
    a,b=Path(backup.code.__file__),root/'runtime/robot_stop.py'
    store('servo_identity.json',dict(imported=str(a),reference=str(b),hash=hashlib.sha256(a.read_bytes()).hexdigest(),
         registered=hashlib.sha256(b.read_bytes()).hexdigest(),equal=a.read_bytes()==b.read_bytes()))
    assert a.read_bytes()==b.read_bytes()
    dir=out/'external';dir.mkdir()
def setup_brake(r):
    setup_lean(r);initialize(r)
class Parking(Lean):
    def __init__(self,loc,r):
        super().__init__(loc,r)
        self.on_call=r.trigger;self.outgoing=[];self.in_hold=False;self.trip=None
        self.physical_id=(self.actual.model._address,self.actual.data._address)
    def finish_motion(self):
        super().finish_motion()
        if self.f.k==self.on_call and self.w.steps==self.step(self.f.k)+self.m:
            self.emergency(self.resources.cause)
    def emergency(self,cause):
        w=self.w;self.trip=now()
        require(self.slot.item is not None and self.bk.pending is not None and not self.slot.unknown and w.active,'PREEMPT')
        self.abandoned=self.slot.item
        self.slot.revoke()
        self.d['stage1g_owner_revoked']=cause
        self.signal=dict(cause=cause,k=self.f.k,s=self.f.t,e=self.actual.data.time,
           source_capture=self.f.capture,ns=self.trip,before=w.steps,predecessor=w.active_receipt_index,
           model=self.physical_id,discarded_tau=self.abandoned.action.joint_torque_command_nm,
           stop_preview=self.bk.pending[2],track_owner=self.plan.lease.request,worker_pending=self.up.job is not None)
        # Preview computed at s cannot be relabelled as a measurement at e.
        # Select only A.5 from a fresh independent encoder and robot cuff pair.
        self.bk.pending=None
        self.external_history=len(self.d['command_response_history'].rows)
        self.external_parent=self.d['command_response_history'].rows[-1]['receipt_index']
        raise Trip(cause)
    def check_parent(self,r):
        w=self.w;p=self.actual
        require(w.active and r is w.applied_commands[-1] and r['applied'] and w.steps%20==self.m%20 and
           r['receipt_index']==w.active_receipt_index==len(w.applied_commands)-1 and r['native_steps']==20
           and r['end_physics_s']==p.data.time and r['effect_step']+20==w.steps and not w.limit_violations,'PARK_PARENT')
        require(self.slot.revoked and not self.slot.unknown and self.slot.item is None and
            self.physical_id==(p.model._address,p.data._address) and np.array_equal(r['command_torque_nm'],p.data.ctrl[p.actuator_ids]),'PARK_AUTH')
    def external_write(self,recid,cmd,m,cuff,t):
        w=self.w;p=self.actual
        self.check_parent(w.applied_commands[-1])
        require(recid==len(w.applied_commands) and m.new_sample and cuff.new_sample and
             cuff.sample_time_s==m.sample_time_s==m.control_velocity_sample_time_s==p.data.time,'PARK_SAMPLE')
        a=self.bk.live.mode
        require(a in ('EXTERNAL_STOP','EXTERNAL_HOLD') and (a=='EXTERNAL_HOLD' or not self.in_hold),'PARK_TRANSITION')
        self.in_hold=a=='EXTERNAL_HOLD'
        r=native_prepare(w,cmd,source_sample_time_s=m.sample_time_s)
        # The active sampling phase during STOP is the external encoder clock;
        # retain the start of THIS acquisition as conservative wall source.
        r.update(receipt_source_lookup_ns=r['source_capture_ns'],source_capture_ns=t,source_step=w.steps,effect_step=w.steps,
                 raw_nm=cmd.unclipped_joint_torque_nm.copy(),external_owner=True,supervisor_mode=a,
                 parent=w.active_receipt_index,cuff_sample_time_s=cuff.sample_time_s,target=self.bk.live.target)
        r['attempt_ns']=now()
        def act():
            require(self.slot.revoked and not self.slot.unknown and w.active_receipt_index==r['parent'],'STOP_REVOKED')
            self.raw_write(cmd)
            r['available_ns']=now()
            require(np.array_equal(p.data.ctrl[p.actuator_ids],r['command_torque_nm']),'PARK_WRITE')
        def confirm(receipt):
            require(r is receipt and r['applied'] and r['receipt_index']==recid==w.active_receipt_index,'PARK_ACK')
            self.outgoing.append(r)
            r['ack_ns']=now()
        w.apply(cmd,act,source_sample_time_s=m.sample_time_s,prepared=r,commit=confirm,catchup=False)
        return r['apply_ns']
    def external_step(self,recid):
        w=self.w;r=verify_active(w)
        require(r is self.outgoing[-1] and r['external_owner'] and self.slot.revoked and w.active and
                recid==w.active_receipt_index and r['effect_step']+r['native_steps']==w.steps and r['ack_ns']>=r['available_ns'],'PARK_STEP')
        self.guard.step()
        require(not w.limit_violations and w.steps==r['effect_step']+r['native_steps'] and
             len(w.native_states)+getattr(self,'deferred_states',0)==w.steps,'PARK_NATIVE')
    def stop(self):
        w=self.w;r=w.applied_commands[-1];p=self.actual
        self.check_parent(r)
        recovery=getattr(self,'recovery',False)
        require(self.external_parent==w.active_receipt_index,'INFLIGHT')
        if recovery:
            require(w.phase_records[-1]['phase']=='ACTIVE_RECOVERY' and self.signal['k'] is None,'PRETASK_ONLY')
        else:require(self.phase==self.clock.st.phase,'PARK_PHASE')
        # The TRACK observation clock has stopped. The external path performs
        # its own 200 Hz measurements at its source as in original loaded_trial.
        w.capture=lambda:None
        signal=self.signal
        row=dict(time_s=p.data.time,task_elapsed_s=None if recovery else p.data.time-self.start_t,
                 phase='ACTIVE_RECOVERY' if recovery else self.phase.value)
        try:
            failure=self.resources.brake(self,r,out/'external',row,self.trip)
            self.status='PARK_VIOLATION' if failure else 'EXTERNAL_OBSERVATION_COMPLETE'
            self.reason=failure or 'OPEN_ENDED_NOT_RESUMED'
            require(w.steps==signal['before']+sum(x['native_steps'] for x in self.outgoing),'PARK_COUNT')
            require(self.d['command_response_history'].rows[-1]['receipt_index']==self.external_parent,'STALE_TRACK_COMMIT')
            store('external/proof.json',dict(trigger=signal,world=w.steps,last=w.active_receipt_index,
                writes=len(self.outgoing),last_mode=self.bk.live.mode,track_mutated=False,track_reissued=False,
                task_success=False,stop_outcome=self.status))
        finally:
            w.active=False
            store('signal.json',signal)
            store('external/commands.json',self.outgoing)
    def run(self,proc,ticks):
        try:super().run(proc,ticks)
        except Trip:
            speed.end_frame()
            self.stop()
        else:raise RuntimeError('TRIGGER_UNREACHED')
if __name__=='__main__':trial(int(sys.argv[1]),int(sys.argv[2]),cls=Parking,setup=setup_brake)
