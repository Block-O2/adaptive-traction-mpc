from __future__ import annotations
from common import Box, C, H, Miss, RUSAGE_THREAD, commit_return, copy, cpu, getrusage, guard6, handoff, hashlib, lab, native_prepare, normal_endpoint_ready, now, np, out, pickle, policy, replace, require, planner, revised, rt, speed, store, study, table, tier3, types, until, upper
from admission import JointSensor, Permit, Slot, bind_grid, completed_predecessor, feedback, finite_hold, restore, signature, true_delta, verify_active
from preparation import binds, guard_factory, monitor_factory, present, same_projection, shape
from native_lane import Engine, interface, offer, take

import prepared as pr
from sensors import validate
from prepared import seal,config_id,compatible,original_tool
import native_lane as span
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
def vec(a,n):
    require(type(a) is np.ndarray and a.dtype==np.float64 and a.shape==(n,),'RECEIPT_VECTOR')
    return a.tobytes()

def bind(r,o,q,v):
    require(r['supervisor_mode']=='TRACK' and r['source_sample_time_s']==o.sample_timestamp_s and
            r['validation_model_version']==str(o.human_model_version) and
            vec(r['validation_state'],4)==vec(o.as_array(),4),'RECEIPT_MODEL')
    require(vec(r['validation_reference_q_rad'],2)==vec(q,2) and
          vec(r['validation_reference_dq_rad_s'],2)==vec(v,2),'RECEIPT_REFERENCE')
from repetition import Repetitions,CommitScope
import rep_grid
class Task(Repetitions):
    collect_after_offer = True
    native_tail = True
    quiet = True
    reserve_steps = 1

    def enforce(self,c,apply,*,source_sample_time_s,commit=None,prepared=None,**kw):
        bind(prepared,self.f.obs,self.ref[0],self.ref[1])
        return self._attest_enforce(c,apply,source_sample_time_s=source_sample_time_s,commit=commit,prepared=prepared,**kw)

    def _attest_enforce(self,command,apply,*,source_sample_time_s,commit=None,prepared=None,**kw):
        require(self.slot.item is not None and not self.slot.unknown and not self.slot.revoked,'BINDING_BEFORE_SIGNATURE')
        self.commit_key=witness(self.w,command,prepared,self.event,self.strict,True)
        return self._staged_enforce(command,apply,source_sample_time_s=source_sample_time_s,
                            commit=commit,prepared=prepared,**kw)

    def _staged_enforce(self,command,apply,*,source_sample_time_s,commit=None,prepared=None,**kw):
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

    def preload(self,c):
        try:return self._native_preload(c)
        finally:
            if self.resources.tx.rc==5:
                self.slot.revoke()
                self.slot.unknown=True

    def _native_preload(self,c):
        e=self.event;w=self.w
        prior=completed_predecessor(w) if self.resources.tx.applied_tail else verify_active(w)
        require(prior['native_steps']==19+self.resources.tx.applied_tail
                and w.steps==e['effect']-1+self.resources.tx.applied_tail and
                self.once is c and self.slot.item and not self.slot.revoked,'PORT_SLOT')
        e['arm_ns']=self.resources.tx.ready
        self.buffer,_=take(self,w,c,e,self.due if self.paced else 0,self.origin,self.epoch,self.issue)
        e['source_to_available']=e['available_ns']-e['source_ns']

    def confirm_after_history(self):
        self._staged_confirm_after_history()
        pinned(self.w,self.w.applied_commands[-1],self.commit_key,self.event['ack_ns'])

    def _staged_confirm_after_history(self):
        self._scientific_confirm_after_history()
        e=self.event
        e['after_target_ns']=e['ack_ns']-self.due
        e['service_start_ns']=e['begin_ns']
        # The user requires separate co-reporting of the old local deadlines.
        # The original C1b contract checks A and forbids integrating until ACK.
        require(e['ack_ns']>=e['installed_ns']>=e['authorized_ns']>=e['veto_source_ns']>=e['parent_end_ns']
                >=e['restore_ns']>=e['available_ns']>=e['writer_ns']>=e['candidate_ns'],'STAGE_ORDER')

    def _scientific_confirm_after_history(self):
        self._session_confirm_after_history()
        r=self.w.applied_commands[-1]
        key=(self.plan.phase,self.plan.s.digest) if self.plan.kind=='rest' else None
        if getattr(self,'rest_id',None)!=key:self.rest_since=r['start_physics_s']
        self.rest_id=key
        r.update(stage1g_reference_schedule_digest=self.plan.s.digest,stage1g_reference_acceleration_rad_s2=self.ref[2].copy())

    def _session_confirm_after_history(self):
        w=self.w
        if self.slot.unknown:
            r=w.applied_commands[-1]
            require(r['applied'] and w.active_receipt_index==r['receipt_index'] and self.phys_act is self.d['last_command']
                  and r['effect_step']==w.steps and r['native_steps']==0 and self.d['command_response_history'].rows[-1]['receipt_index']==r['receipt_index']
                  and np.array_equal(r['q_ref_rad'],self.ref[0]) and np.array_equal(r['dq_ref_rad_s'],self.ref[1]),'ACK_OR_HISTORY')
            self.slot.confirm(r['parent'],r['receipt_index'])
            r.update(lease_id=self.plan.lease.request,lease_sha=self.plan.s.digest,task_phase=self.phase.value)
            self.event.update(ack_ns=now(),apply_ns=r['apply_ns'],index=r['receipt_index'])

    def __init__(self,loc,r):
        self._setup_feedback(loc,r)
        # Reuse the commissioned lane, with TASK storage and the same physical owner.
        require(r.retain_lane,'ONE_LANE')
        self.native_records,self.native_clocks=r.native_storage
        self.engine=e=r.front.engine
        require(not e.active and e.plant is self.plant and e.key()==e.binding and
                bytes(e.watch)==bytes(self.watch.data) and e.lane and e.lib is r.lib,'RETAIN_PHYSICAL_OWNER')
        e.rec=self.native_records;e.times=self.native_clocks
        self.published=False
        self.due=None
        self.actual=self.plant
        self.frozen=copy.copy(self.plant)
        self.at_sample=Box(time=self.start_t)
        self.ref_hist=self.d['contract'].reference_motion_history
        self.phys_clock=self.ref_hist.clock
        self.w.prepare_apply=self.arrival;self.w.next_control_tick=self.follow
        self.fast_monitor=self.d['true_physics_monitor']
        assert self.fast_monitor.stage=='TASK'
        self.trace_size=0
        # Connect the measurement, guard and observer to the session.
        self.need_compare=getattr(r,'test',False)
        binds(self)
        p=self.actual;case=self.d['measurement_layer'].case
        require(p is r.layout.plant and case is r.case0 and r.view.case==replace(case,preprocessing_enabled=False) and r.view.layer is None,'CUFF_ID')
        self.sensor=r.view
        self.cuff_backup=self.sensor.read_sensor
        self.sensor.read_sensor=self.cuff_read
        self.saved_observe=self.actual.observe
        self.original_update=self.d['observer'].update
        self.actual.observe=self.read
        self.d['observer'].update=self.update
        self.latest=None;self.comp=[0,0,0]
        self.ready_at=self.w.steps
        self.orig_h=len(self.actual.interface_history)
        # Keep the original global grid and the command receipt interlock.
        self.mode=r.mode
        self.strict=self.mode=='enforce'
        self.paced=self.mode!='science'
        self.epoch=self.w.samples[-1]['source_capture_ns']
        self.absolute=False
        self.origin=self.start
        self.failed=None;self.timebase='ACTUAL_FIRST_TASK_SENSOR_WITH_FRESH_SCIENTIFIC_PREFIX'
        self.orig_cap=self.w.capture
        self.w.capture=self.capture
        self.apply0=self.w.apply
        self.w.apply=self.enforce
        self.shadow=False
        self.actual_req=None
        self.sample_release=self.epoch
        # Attach verified prepared maps and immutable geometry.
        h=self.d['contract']
        self.config=h
        require((r.entry_id if hasattr(r,'entry_keys') else config_id(h))==pr.mapper_id,'MODEL_PREPARATION')
        self.original_prepare=h.prepare
        self.checkmap=r.test
        self.exact_maps=0;self.readmaps=0
        self.bounds=self.loc['clearance']
        self.cconfig=self.bounds.shank_contract,self.bounds.envelope,self.bounds.use_monotonic_certificate
        roots=(h.spec,h.human_model,h.cuff_allocator,self.belief,*self.cconfig,h.position_gain,h.velocity_gain)
        if hasattr(r,'sealed_roots'):
            previous,self.content=r.sealed_roots
            require(all(x is y for x,y in zip(previous,roots)) and guard6.same(self.content),'PRESEALED_CHANGED')
        else:self.content=seal(*roots)
        self.d['contract'].prepare=self.prepared_map
        self.map_bundle=r.entry_bundle
        self.scoped=None
        self.execute.__wrapped__.__globals__['tool_increment_certificate']=self.tool
        self.tools=0
        self.guard.write=types.MethodType(r.check_guard,self.guard)
        self.history_query=self.d['command_response_history'].average
        self.d['command_response_history'].average=self.response
        self.weighted=None;self.hits=0
        tier3.sleeve=r.correction
        self.speed_computed=0
        require(self.m>2,'STAGING_PHASE')
        self.buffer=None
        self.once=None
        self.wait_sensor=getattr(r,'wait_sensor',True)
        # Handoff from the last actual recovery command.
        self.front=front=r.front
        require(front.E==self.w.epoch_ns and self.w is front.w and self.actual is front.p
                and front.entered and not front.unconfirmed and front.buffer is None,'PREFIX_HANDOVER')
        self.epoch=front.E+self.start*H
        self.absolute=True
        self.timebase='UNINTERRUPTED_ORIGINAL_STARTUP_EPOCH'
        self.sample_release=front.e['start']
        self.handoff_actual=front.e['handoff_ns']
        self.delay0=front.e['source_ns']-self.epoch
        if self.paced:
            require(self.delay0>=0 and self.w.samples[-1]['source_capture_ns']==front.e['source_ns'],'GLOBAL_CAUSALITY')
        if front.failed is not None:
            require(not self.strict,'ADVANCE_AFTER_PREFIX_FAILURE')
            self.shadow=True
        require(self.m==20 and self.w.steps==self.start,'SINGLE_BOUNDARY_REQUIRED')
        self.w.veto=self.shared=JointSensor(self)
        self.solved_at=-1
        self.shared.aux=None
        self.nvalid=0
        f=r.lib.arm_if_working;f.argtypes=[C.c_void_p]*3;f.restype=C.c_int
        self.try_arm=f;self.loop=0
        p=self.frozen
        require(p._measured_robot_model is r.track_robot and p._control_velocity_robot_model is r.first_velocity and
                p is not self.actual,'VIEW_ID')
        if r.oracle:
            r.oracle_plant=copy.copy(p)
            r.oracle_plant._measured_robot_model=r.mirror_robot
        p._control_velocity_robot_model=r.track_robot
        r.view_d5=p
        from task_cpp_bridge import Live
        self.core=Live(self,r)
        self.execute.__wrapped__.__globals__['task_propose']=self.core.propose

    def _setup_feedback(self,loc,resources):
        self.lead=resources.lead
        self.first_period=resources.first
        require(1<=self.lead<=9 and 7<=self.first_period<=10,'TIMING')
        self._bind_watchdog(loc,resources)

    def _bind_watchdog(self,loc,resources):
        self.resources=resources
        self.init_start=now()
        # Precompiled RT function, no instrumentation generated on the live boundary.
        self._open_task(loc,resources.m)
        self.watch=monitor_factory(resources)(self.guard,resources.fun,resources.limit*20+20,resources.compare)
        self.guard.physical=self.watch.check
        if getattr(resources,'native_entry',False):
            self.watch.check()
            require(len(self.guard.native)==1 and self.guard.native[0][0]==self.plant.data.time,'ENTRY_PHYSICAL')
        self.belief=loc['updater'].snapshot()
        self.bindings=None
        if hasattr(resources,'entry_keys'):
            self.origin_model=resources.entry_keys(loc,self.belief)
        else:self.origin_model=lab.model_key(self.belief,loc['clearance'])
        require(self.origin_model==lab.key,'MODEL')
        self.pointers=(self.d['model'],self.d['contract'],self.d['allocator'],self.loc['clearance'])
        self.tail=copy.copy(self.w.applied_commands[-1])
        self.init_end=now()
        self._pre=k=self.w.steps
        self._sample=self.w.samples[-1]
        # Original search by identity is O(number of receipts). The private session
        # appends exactly one pending receipt and never moves or recycles entries.
        fn=self.w.apply.__func__
        assert fn.__name__=='apply'
        self.w.apply=types.MethodType(resources.apply,self.w)
        self.tau0=self.plant.last_joint_torque.copy()
        self.epoch_sample=self.w.samples[-1]['source_capture_ns']

    def _open_task(self,loc,m):
        self._bind_session(loc,m)
        self.install();self.history=[];self.changes=[];self.decisions=[];self.provenance=[]
        self.active=None;self.eligible=False;self.status='RUNNING';self.reason=''
        self.start_t=self.plant.data.time
        self.init_repetitions()
        self.w.runtime['stage1g_phase']=upper.OUT
        if not getattr(getattr(self,'resources',None),'native_entry',False):self.guard.physical()
        self.d['task_phase_version']=0

    def _bind_session(self,loc,m):
        self.loc=loc;self.m=m
        self.d=d=loc['runtime'];self.w=w=d['wall_session'];self.plant=d['plant']
        self.start=w.steps;self.step=bind_grid(w.steps);self.first=w.active_receipt_index
        require(m==self.resources.m==20 and self.resources.first_pred.span==.005,'PREDICT_SHIFT')
        self.pred=self.resources.first_pred;self.slot=Slot();self.sealed=None
        self.prev=None;self.frames=[];self.events=[];self.predictions=[]
        self.clock=study.Task();self.clock.st=loc['task_state']
        require(rt.at_goal(loc['spec'],loc['observation'].as_array()[:2],loc['observation'].as_array()[2:],
                        loc['spec'].start_return_target_rad),'RECOVERY_NOT_VALID')
        require(d['active_recovery_result']['succeeded'] and not d['startup_alignment_active'] and
                not d.get('model_transfer') and not d.get('plan_to_activate'),'HANDOFF_PRECONDITION')
        self.guard=g=guard_factory(self.resources)(loc,self.slot)
        w._step=self.native
        self.plant.apply_executable_command=self.write
        self.raw_write=g.writer
        g.writer=self.output
        self.execute=self.resources.arm
        self.execute.__wrapped__.__globals__['check']=self.admit
        self.phys_act=None

    def audit(self):
        r=self.resources
        require(r.robot_same>=len(self.frames) and (not r.oracle or r.robot_checked==r.robot_same),'HELPER_UNUSED')
        return self._overlap_audit()

    def _overlap_audit(self):
        self.materialize()
        self._scientific_audit()

    def _scientific_audit(self):
        a=self.w.applied_commands[self.first:]
        n=len(self.frames);L=np.array(self.guard.native)
        require(len(L)==20*n+1 and n+1==len(self.history)==len(a),'HISTORY_COUNT')
        require(not self.slot.unknown and not self.w.limit_violations,'TAIL')
        ids=self.first+np.maximum(0,(np.arange(20*n)-self.m)//20+1)
        require(np.array_equal(ids,L[1:,1]),'STEP_OWNER')
        require(np.array_equal(np.array([x['command_torque_nm'] for x in a])[ids-self.first],L[1:,7:13]),'ACTUAL_INPUT')
        for i,(captured,tau) in enumerate(self.frames):
            r=a[i+1];e=self.events[i];h=self.history[i+1]
            require(r['effect_step']==self.step(i)+self.m and r['parent']==a[i]['receipt_index']
                  and r['native_steps']==(20 if i+1<n else 20-self.m)
                  and np.array_equal(tau,r['command_torque_nm'])
                  and r['start_physics_s']==a[i]['end_physics_s'] and h['time_s']==L[(i+1)*20,0]
                  and np.array_equal(h['evaluation_only_human_state'],L[(i+1)*20,25:29])
                  and captured<e['candidate_ns']<=e['available_ns']<=e['apply_ns']<=e['ack_ns'],'CHAIN')
            if 'sampled_parent' in e:
                require(self.m==20 and e['sampled_parent']==r['parent'] and
                        e['veto_source_ns']<=h['capture']==e['sampled_ns']<=e['veto_read_ns']<=e['authorized_ns']<=e['installed_ns']<=e['ack_ns'] and
                        (e['apply_ns']==e['available_ns'] if getattr(self,'strict',False)
                         else e['installed_ns']<=e['apply_ns']<=e['ack_ns']) and
                        e['ack_ns']<=self.events[i+1]['begin_ns'],'CURRENT_SAMPLE_ORDER')
            else:require(e['ack_ns']<h['capture'],'POST_COMMIT_SAMPLE')
        store('physical_proof.json',dict(commands=n,steps=20*n,first=self.first,last=a[-1]['receipt_index'],
             tail_steps=a[-1]['native_steps'],charged_predecessor=self.m,verified_native_torque=len(ids),
             next_samples=n,nonempty_task_owners=sum(x['native_steps']>0 for x in a[1:]),
             terminal_unused_only=(self.m==20),limit_violations=self.w.limit_violations))

    def pull(self):
        b=self.engine
        job=self.up.job
        if (not job or job.plan or not b.lane or not b.active or getattr(b,'load',None) is None):return
        k=self.f.k;e=self.event
        require(job.b>k and job.base is self.plan and self.up.proc.pending is job and
                self.w.steps==self.step(k) and self.slot.item and not self.slot.unknown,'RECEIVE_OWNER')
        # Only a nonblocking read. When little time remains and another
        # service is available, leave the packet in the existing socket.
        t=now();slack=self.due-t
        e.update(pull_slack_ns=slack,job_target=job.b)
        if self.paced and slack<1150000 and job.b>k+1:return
        x=b.load
        require(x is self.resources.tx and x.close_parent and self.buffer is None,'SECOND_SLOT')
        state=self.try_arm(b.lane,b.ptr,C.byref(x))
        require(state!=-1,'DUPLICATE_PORT')
        if state==0:
            # Nothing to overlap. Fall back to the same synchronous actor.
            e['finished_before_offer']=True
            return
        b.load=None
        self.loop+=1
        e['submitted_ns']=now()
        ok=self.up.collect(job,now())
        e.update(pulled=ok,collect_end_ns=now())
        require(self.up.job is job and self.up.p is job.base and
                self.slot.item.parent==self.w.active_receipt_index and not self.slot.unknown,'EARLY_OWNER')
        if ok:
            require(job.f.capture<=job.done[0]<=e['collect_end_ns'] and hasattr(job,'sealed_version'),'INVALID_STATIC')
            e['collected_request']=job.idx

    def finish_motion(self):
        # Always join even if a packet was rejected. Never leave a live write
        # unobserved or use it to drive the next step after a rejection.
        try:
            if hasattr(self,'up'):self.pull()
        finally:self._steady_finish_motion()

    def _steady_finish_motion(self):
        try:return self._lean_finish_motion()
        finally:
            lane=getattr(self,'manual',None)
            if lane is not None:
                self.engine.lane=lane
                self.manual=None

    def _lean_finish_motion(self):
        self._overlap_finish_motion()
        self.ready_at=self.w.steps

    def _overlap_finish_motion(self):
        e=self.engine;w=self.w
        try:
            span=e.join()
        finally:
            r=w.applied_commands[w.active_receipt_index]
            w.steps+=e.block.done;r['native_steps']+=e.block.done;r['end_physics_s']=self.actual.data.time
            self.d['plant']=self.actual;self.ref_hist.clock=self.phys_clock
            self.frozen.data=self.actual.data
        require(self.trace_size==e.idx and r['effect_step']+r['native_steps']==w.steps and self.actual.data.time==span[-1,0],'ACTUAL_STEP')
        self.trace_size+=len(span)
        p=self.actual;p._interface_value=interface(span[-1]);p._native_tuple=None

    def save(self):
        self.core.save()
        self.save_repetitions()
        self.buffer=None
        w=self.w
        store('D_RESULT.json',dict(status=self.status,reason=self.reason,task_elapsed_s=self.plant.data.time-self.start_t,
                   steps=w.steps-self.start,ticks=len(self.frames),m=self.m))
        store('D_TRACE.json',self.history);store('D_EVENTS.json',self.changes)
        store('receipts.json',w.applied_commands[self.first:]);store('prewrite.json',self.guard.fast)
        table('latency.csv',self.events);table('clock.csv',self.decisions);table('plans.csv',self.provenance)
        if hasattr(self,'up'):
            store('worker_events.json',dict(cancelled=self.up.closed,events=self.up.events))
        if self.predictions:
            np.savez_compressed(out/'prediction.npz',data=np.array([[np.concatenate((s.q,s.v,s.a,s.w,s.gap,s.bound)) for s in t[:2]] for t in self.predictions]))
            store('history_windows.json',[p[-1] for p in self.predictions])
        np.save(out/'physical.npy',np.array(self.guard.native))
        store('physics.json',self.d['true_physics_monitor'].record())
        store('timing_notes.json',dict(init_start=self.init_start,init_end=self.init_end,
                  epoch_sample=self.epoch_sample,watch=self.watch.n,slow=self.watch.slow,exact_checks=self.watch.trial,
                  b_same=self.loc['updater'].snapshot() is self.belief))
        store('origin.json',dict(steps=self._pre,prior=self.tail,sample=self._sample,model=self.belief.sequence,
                    initial=self.tau0,reference=self.loc['reference_state']))
        store('recovery.json',self.d['active_recovery_result'])
        store('limits.json',dict(torque=self.plant.torque_limits_nm,rom=self.guard.rom,robotv=rt.CR12_VELOCITY_LIMITS_RAD_S))
        store('project.json',dict(compare=self.need_compare,counts=self.comp,stats=dict(speed.stats),shared=lab.tick42.hits,
               final_interface_records=len(self.actual.interface_history),case=vars(self.sensor.case)))
        store('grid.json',dict(mode=self.mode,timebase=self.timebase,epoch=self.epoch,origin=self.origin,
           global_epoch=self.w.epoch_ns,first_failure=self.failed,after_first_diagnostic=self.shadow,
           claim_full_session=False,stage=self.status,last_step=self.w.steps,unknown=self.slot.unknown,
           revoked=self.slot.revoked,original_clock_ns=self.w.epoch_ns))
        store('mapped.json',dict(read=self.readmaps,pair=self.exact_maps,guards=len(self.content),
               signature=pr.mapper_id.hex(),kind='reference_only_static' ))
        store('reuse.json',dict(geometry=self.tools,weighted=self.hits))
        store('stage.json',dict(semantics='C1b reversible actuator write followed by final simulated pre-step veto',
          enforce=self.strict,wait_sensor=self.wait_sensor,wall_confirm_before_grid_required=False,
          not_hardware_or_gate_c=True))
        store('session.json',dict(from_startup=True,global_epoch=self.front.E,task_grid=self.epoch,task_origin=self.start,
          handoff=self.handoff_actual,actual_source=self.front.e['source_ns'],native_delta=self.m,first_phase_failure=self.front.failed,
          first_task_failure=self.failed,final_step=self.w.steps,task_world=self.status,ended_ns=now()))
        store('handoff_checks.json',dict(same_owner=self.engine is self.front.engine,static=hasattr(self.resources,'sealed_roots'),
                matched_models=bytes(self.engine.watch)==bytes(self.watch.data),extended_spin=self.resources.spin))
        store('joint_observation.json',dict(same_mjdata=True,compared=self.shared.compared,
              live=self.shared.n,monitor='previous actual command',delta=20,aux_rows=self.shared.slew))
        store('slew.json',dict(verified=self.nvalid,same_event=True))
        store('bind.json',dict(checks=self.resources.key_reads,reads=self.watch.n,receipt=self.first))
        collected={x.get('collected_request') for x in self.events}
        store('gap.json',dict(polls=self.loop,first=self.start,hit=sum(x.get('pulled',False) for x in self.events),
                 prior_or_at_fork=[j['idx'] for j in self.provenance if j['idx'] not in collected]))

    def entry(self,f):
        e=self.event
        e['entry_start_ns']=now()
        p=self._quick_entry(f)
        require(self.resources.key_reads==2,'ENTRY_CHECK_COUNT')
        e['entry_ns']=now()
        return p

    def _quick_entry(self,f):
        p=self.resources.initial(f)
        p.row['outbound_entry']=True
        require(np.array_equal(lab.jet(p.x(0))[:2].ravel(),self.loc['reference_state']),'INITIAL_REFERENCE')
        if getattr(self,'first_period',10)!=10:
            p=replace(p,lease=replace(p.lease,end=self.step(self.first_period)))
        self.sealed=revised.version(p)
        return p

    def arrival(self,c,*,source_sample_time_s):
        e=self.event;w=self.w
        require(self.reserve_steps==1 and self.m==20 and self.once is not c and self.slot.item
            and self.slot.last<w.active_receipt_index and not self.slot.unknown and not self.slot.revoked
            and source_sample_time_s==self.f.t,'PRELOAD')
        self.eligibility(self.plan)
        self.slot.item.check(w.active_receipt_index,e['effect'],c,self.ref,self.phase)
        if self.paced and self.due-(self.actual_req or self.epoch)>=100000000:self.issue('PLAN_EXPIRED_AT_GRID')
        self.once=c
        offer(self,w,c,e,self.due if self.paced else 0)
        return self._staged_arrival(c,source_sample_time_s=source_sample_time_s)

    def _staged_arrival(self,c,*,source_sample_time_s):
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

    def frame_observer(self,m):
        if self.latest is None:
            return self.front.reuse_final(self.d,m,self.d['model'])
        return self._lean_frame_observer(m)

    def _lean_frame_observer(self,m):
        if self.latest is None:return self._session_frame_observer(m)
        mm,g,o,it=self.latest
        require(mm is m and g is self.d['model'] and m.sample_time_s==o.sample_timestamp_s
          and o.human_model_version==str(self.d['model_sequence'])=='351'
          and it is self.d['observer']._last,'LATEST')
        result=replace(o,human_model_version='belief_351'),it
        if self.need_compare:
            y,j=self.original_update(m,g,human_model_version='belief_351')
            require(j is it and np.array_equal(y.as_array(),result[0].as_array()),'OBSERVER_MISMATCH')
            self.comp[2]+=1
        return result

    def _session_frame_observer(self,m):
        return self.d['observer'].update(m,self.d['model'],human_model_version='belief_351')

    def follow(self):
        self._shared_follow()
        if self.front.crosscheck:
            z=self.shared.last[-1]
            prev=self.earlier
            true_delta(z,self.observed_command,prev)
            self.nvalid+=1

    def _shared_follow(self):
        e=self.event;w=self.w
        require(self.slot.unknown and self.solved_at==w.steps==e['effect'] and
                w.samples[-1]['source_capture_ns']==e['sampled_ns'] and
                w.active_receipt_index==e['sampled_parent']+1,'NO_CURRENT_RECEIPT')
        self.confirm_after_history()
        e['native_end_ns']=e['parent_end_ns']

    def frame(self,k):
        if self.front.crosscheck:
            self.earlier=self.d['monitor'].latest
            self.observed_command=self.d['last_command']
        return self._ongrid_frame(k)

    def _ongrid_frame(self,k):
        self.wall_start=now();self.cpu_start=cpu()
        self.stat0=getrusage(RUSAGE_THREAD)
        f=self._lean_frame(k)
        row=self.event;s=self.deadline(self.step(k));t=self.deadline(self.step(k)+self.m)
        row.update(release_ns=s,read_start=self.sample_release,deadline_ns=t,thread_start=self.cpu_start,
                   clock=self.mode,first_diagnostic=self.shadow,measurement_ns=self.w.samples[-1]['host_materialized_ns'])
        if self.paced:require(f.capture>=s,'FUTURE_SENSOR')
        self.due=t
        return f

    def _lean_frame(self,k):
        f=self._session_frame(k)
        f.cuff=self.sensor.sample()
        return f

    def _session_frame(self,k):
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
        rep_grid.verify_tick(w.steps,k,self.resources.witness,f.t,-1 if self.prev is None else self.prev.k)
        f.native_step,f.witness,f.rep=w.steps,float(self.resources.witness[k]),self.rep
        require(planner.sample_ok(f,k,self.prev) and f.obs.human_model_version=='belief_351','SAMPLE')
        self.f=f
        self.event=dict(k=k,n=n,parent=r['receipt_index'],s=f.t,source_ns=f.capture,begin_ns=self.begin,observer_ns=now())
        self.events.append(self.event)
        return f

    def begin_motion(self,count):
        if count!=self.reserve_steps:return self._staged_begin_motion(count)
        eng=self.engine;lane=eng.lane
        require(not eng.active and lane is not None,'SPAN_OWNERSHIP')
        eng.lane=None
        try:self._staged_begin_motion(count)
        except BaseException:
            eng.lane=lane
            raise
        self.manual=lane

    def _staged_begin_motion(self,count):
        if count==self.m and self.w.steps%20==0:count-=self.reserve_steps
        self._overlap_begin_motion(count)

    def _overlap_begin_motion(self,count):
        w=self.w
        r=self.verify_span(count)
        self.engine.begin(w.active_receipt_index,r['command_torque_nm'],count,20-r['native_steps'],
                          w.steps-self.start,self.release(w.steps))

    def run(self,proc,ticks):
        owner=self.resources.owner
        try:
            self._scientific_run(proc,ticks)
        except Miss as error:
            owner.stop(error)
            self.status='STRICT_REJECT'
            self.reason=str(error)
            require(self.w.steps<=self.event['effect'] if 'effect' in self.event else self.w.steps<=self.step(self.f.k)+self.m,
                    'ADVANCE_AFTER_REVOKE')
        except BaseException as error:
            owner.stop(error)
            raise
        finally:
            owner.stop()
            owner.shutdown_lane()
            owner.cleanup(self.materialize)
            owner.cleanup(self.front.collect)

    def _scientific_run(self,proc,ticks):
        for k in range(ticks+1):
            self.begin=now()
            speed.begin_frame()
            f=self.frame(k)
            if k==0:
                p=self.entry(f)
                self.up=planner.Pipeline(proc,p)
                self.up.rep=1
                from repetition import snapshot
                snapshot(self,f,'ENTRY')
            p=self.up.p
            if self.terminal>=0:
                p=self.bridge(f,p)
            self.trace(f,lab.jet(p.x(k)))
            if self.terminal<0:
                phase=self.read_clock(f,p)
            else:
                phase=upper.RET
                self.decisions.append(dict(k=k,t=f.t,old='TRANSITION',candidate='TRANSITION',phase='TRANSITION',
                        receipt_ready=True,hold=0.,elapsed=f.t-self.resources.witness[self.terminal],
                        receipt=self.w.active_receipt_index))
            if phase is upper.TP.COMPLETE and self.rep==self.resources.total:
                self.status='COMPLETE'
                self.w.active=False
                self.slot.revoke()
                self.w.applied_commands[-1].update(cancelled_tail=self.m,world_end=self.w.steps)
                break
            require(k<ticks,'SESSION_LIMIT')
            if self.terminal>=0:phase=upper.RET
            self.event.update(rep=self.rep,local_k=k-self.rep_k,transition=self.terminal>=0,
                              version=self.d['task_phase_version'])
            p,ref=self.plan_for(f,phase)
            self.ready(p,f,phase,ref)
            speed.end_frame()
            if (k<2 or k%250==0) and not getattr(self,'quiet',False):print('progress',k,self.w.steps,self.w.active_receipt_index,self.phase.value,p.kind,f.obs.as_array(),flush=True)
        self.audit()

    def activate(self,j,p,phase,f):
        q=self._prepared_activate(j,p,phase,f)
        if q.kind=='rest' and phase is q.phase is upper.HOLD:
            remaining=lab.spec.hold_duration_s-self.clock.st.hold_elapsed_s
            h=finite_hold(remaining)
            if h<10:
                require(self.up.p is q and self.step(f.k+h)<q.lease.end and self.up.job is None
                       and q.begin==f.k and self.slot.item is None,'LEASE_AT_REVIEW')
                prev=q.lease
                q=replace(q,lease=replace(q.lease,end=self.step(f.k+h)))
                self.sealed=revised.version(q)
                self.up.p=q
                self.provenance[-1].update(duration=h,actual_dwell=self.clock.st.hold_elapsed_s,
                         old_end=prev.end,new_end=q.lease.end)
        return q

    def _prepared_activate(self,j,p,phase,f):
        q=self._ongrid_activate(j,p,phase,f)
        a=j.ans
        if 'bottom' in a:
            require(q.kind=='rest' and q.phase is upper.RET and a['bottom']['base']==q.s.digest,'STATIC_BOTTOM')
            self.bottom=a['bottom']
        self.map_bundle=a['map_bundle']
        self.provenance[-1].update(worker_prepare=a['map_time'],ipc=a['size'])
        return q

    def _ongrid_activate(self,j,p,phase,f):
        # The new Owner may not be used if work is missing at the fork.
        if j.plan is None and f.k<=self.bridge_end:
            # This fork must never use a blocking receive, in any mode.
            if not self.up.collect(j,now()):
                if self.paced:self.issue('REVIEW_NOT_RETURNED')
                raise RuntimeError('RESTART_PLAN_LATE')
        if j.plan is None and self.strict:
            if not self.up.collect(j,now()):self.issue('REVIEW_NOT_RETURNED')
        q=self._scientific_activate(j,p,phase,f)
        last=self.provenance[-1]
        self.actual_req=j.f.capture
        self.event['review_ns']=last['static']
        if self.paced and last['static']>self.deadline(self.step(j.b)):
            self.issue('REVIEW_AFTER_SOURCE_GRID')
        return q

    def _scientific_activate(self,j,p,phase,f):
        require(j.b==f.k and j.base is p and self.up.job is j,'FORK')
        self.eligibility(p)
        if not j.plan:
            self.event['science_wait_start_ns']=now()
            require(self.up.collect(j,now()+5_000_000_000),'WORKER')
            self.event['science_wait_end_ns']=now()
        q=j.plan
        require(revised.allowed(j,p,q,f.k-1,phase is q.phase) and policy.source_age(p,q,f.k-1)=='OK','PLAN_ACCEPT')
        self.provenance.append(dict(k=f.k,source=j.f.k,idx=j.idx,phase=j.phase.value,kind=q.kind,origin=q.origin,
            origin_digest=q.row['origin_digest'],digest=q.s.digest,**planner.times(j)))
        self.sealed=j.sealed_version
        self.up.advance(j)
        if p.phase is not q.phase:self.clock.evidence=None
        return q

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

    def tool(self,a,b,*,count):
        require(count==2 and a is b and self.pose==shape(a),'POSE_CHANGED')
        self.tools+=1
        if self.checkmap:require(compatible(original_tool(a,b,count=2),self.cert),'POSE_PROOF')
        return self.cert

    def prepared_map(self,c):
        s=self.plan.s;digest,sig,data=self.map_bundle
        require(digest==s.digest and sig==pr.mapper_id and len(data)==(1 if self.plan.kind=='rest' else 10),'MAP_OWNER')
        k=self.f.k-self.plan.begin
        require(0<=k<10,'MAP_FORK')
        key,value=data[0 if len(data)==1 else k]
        require(key==self.ref.tobytes() and self.plan.valid(self.f.k),'MAP_REFERENCE')
        m,self.cert=pickle.loads(value)
        self.pose=shape(m.execution_target.robot_cuff_target.world_from_cuff)
        require(compatible(c,m.candidate),'MAP_INPUT')
        self.readmaps+=1
        if self.checkmap:
            local=self.original_prepare(c)
            require(compatible(local,m),'MAP_CONTENT_DIFFERENT')
            self.exact_maps+=1
        return replace(m,candidate=c)

    def response(self,a,b,p):
        h=self.d['command_response_history']
        # Fingerprint all rows that can intersect the causal 5 ms window.
        j=len(h.rows)-1
        while j>0 and h.rows[j]['time_s']>a:j-=1
        key=(self.f.k,a,b,p.shape,p.dtype,p.tobytes(),len(h.rows),
             tuple((x['receipt_index'],x['time_s'],x['point'].tobytes(),x['force'].tobytes(),x['moment'].tobytes()) for x in h.rows[j:]))
        if self.weighted is not None and key==self.weighted[0]:
            self.hits+=1
            u,v,doc=self.weighted[1:]
            if self.checkmap:
                x,y,q=self.history_query(a,b,p)
                require(compatible(doc,q) and compatible(u,x) and compatible(v,y),'WEIGHTED_MISMATCH')
            return u.copy(),v.copy(),doc
        x,y,q=self.history_query(a,b,p)
        self.weighted=(key,x.copy(),y.copy(),q)
        return x,y,q

    def eligibility(self,p):
        d=self.d;h=self.config;c=self.bounds
        require(d['model_sequence']==351 and not d.get('stage1g_owner_revoked') and
            not self.slot.revoked and d['contract'] is h and d['model'] is self.pointers[0] is h.human_model
            and d['allocator'] is self.pointers[2] is h.cuff_allocator and self.loc['spec'] is h.spec
            and self.loc['updater'].snapshot() is self.belief and self.loc['clearance'] is c
            and c.shank_contract is self.cconfig[0] and c.envelope is self.cconfig[1]
            and c.use_monotonic_certificate is self.cconfig[2] and guard6.same(self.content)
            and revised.version(p)==self.sealed and revised.environment()==revised.ENV,'VERSION')

    def deadline(self,k):
        return self.epoch+(k-self.origin)*H

    def release(self,n):
        return self.deadline(n) if self.paced else 0

    def capture(self,*,initial=False):
        if self.paced:until(self.deadline(self.w.steps))
        elif self.science_anchor is not None:
            # In unpaced science reproduce the 5 ms releases across the seam.
            # No worker poll, completion test, or adaptive sleep in this clock.
            k=(self.w.steps-self.start)//20
            if k<=self.bridge_end:
                a,stamp=self.science_anchor
                until(stamp+(k-a)*5_000_000)
        self.sample_release=now()
        return self.orig_cap(initial=initial)

    def issue(self,why):
        e=self.event
        e['fault']=e.get('fault','')+('|' if 'fault' in e else '')+why
        if self.failed is None:
            self.failed=dict(k=self.f.k,reason=why,step=self.w.steps,at_ns=now(),target_ns=self.due)
        if self.strict:
            raise Miss(why)
        self.shadow=True

    def ready(self,p,f,phase,ref):
        try:self._session_ready(p,f,phase,ref)
        finally:
            b=getrusage(RUSAGE_THREAD);a=self.stat0
            self.event.update(frame_end_ns=now(),cpu_until_frame_end=cpu()-self.cpu_start,
                  nvcsw=b.ru_nvcsw-a.ru_nvcsw,nivcsw=b.ru_nivcsw-a.ru_nivcsw,
                  minflt=b.ru_minflt-a.ru_minflt,majflt=b.ru_majflt-a.ru_majflt)

    def _session_ready(self,p,f,phase,ref):
        self.plan=p;self.phase=phase;self.ref=ref;self.txn=Box(step=self.step(f.k),parent=self.w.active_receipt_index)
        self.eligibility(p)
        require(handoff.context(f,p),'STATE')
        if f.k==p.begin:require(handoff.reserve(f.obs.as_array()[2:],f.slow,ref),'ARRIVAL_RESERVE')
        self.event.update(owner=p.lease.request,phase=phase.value,source_plan=p.source,origin=p.origin,kind=p.kind,
                          static_ns=now(),effect=self.step(f.k)+self.m)
        self.health(f)
        self.event.update(health_ns=now(),d5_cpu_start=cpu())
        c,_=feedback(self.execute,self.d,f,p,ref)
        self.event.update(end_ns=now(),end_cpu=cpu())
        require(not self.slot.unknown and self.slot.item is None and self.w.active_receipt_index==self.txn.parent+1 and
            self.d['last_command'] is c and self.w.steps==self.txn.step+20 and self.phys_act is c,'FEEDBACK_ACK')
        r=self.w.applied_commands[-1]
        self.prev=f
        self.clock.last=(p,f.k,np.array([r['q_ref_rad'],r['dq_ref_rad_s']]),ref)
        self.frames.append((f.capture,c.joint_torque_command_nm))

    def health(self,f):
        cfg=self.loc['config']
        require(self.w.scientific and self.w.active and not self.slot.revoked,'SIMULATION_ONLY')
        require(self.txn.step==f.native_step==self.step(f.k) and f.t==f.witness,'WRONG_SENSOR_SOURCE')
        validate(f.meas,f.cuff,f.t,cfg['cuff_force_limit_n'],cfg['cuff_moment_limit_nm'])

    def take(self,side):
        require(not self.engine.active and self.w.steps==self.ready_at and
            self.w.steps in (self.start+self.trace_size,) and
            self.w.steps%20==0 and self.resources.witness[self.trace_size//20]==self.actual.data.time,'NATIVE_SAMPLE')
        a=present(self.actual,side)
        if self.need_compare:
            b=self.saved_observe() if side=='human' else self.cuff_backup()
            same_projection(a,b)
            self.comp[int(side=='robot')]+=1
        return a

    def read(self):return self.take('human')

    def cuff_read(self):return self.take('robot')

    def update(self,m,model,**kw):
        o,it=self.original_update(m,model,**kw)
        self.latest=(m,model,o,it)
        return o,it

    def materialize(self):
        if self.published:return
        self._overlap_materialize()
        # Controller never consumes interface_history. Prove that the offline
        # representation preserves every displacement and rotation sample.
        h=self.actual.interface_history
        if not self.need_compare and len(h)!=self.orig_h:raise RuntimeError('UNEXPECTED_HISTORY_OWNER')
        for x in self.native_records[:self.trace_size]:
            if self.need_compare:break
            h.append({'time_s':x[0],'translation_m':x[37:40].copy(),'rotation_rad':x[43:46].copy()})
        self.actual.observe=self.saved_observe
        self.d['observer'].update=self.original_update
        self.sensor.read_sensor=self.cuff_backup

    def _overlap_materialize(self):
        if self.published:return
        x=self.native_records[:self.trace_size];w=self.w;p=self.actual
        self.guard.native.extend(x[:,:37])
        self.published=True
        if len(x):
            require(self.engine.block.result==0 and np.all(np.isfinite(x)),'SPAN_ERROR')
            m=self.fast_monitor;stage=m.stage
            m.minimum_clearance_m[stage]=min(m.minimum_clearance_m[stage],float(min(x[:,3])))
            m.step_count[stage]+=len(x);m.interface_load_observation_count[stage]+=len(x)
            for attr,i in [('maximum_interface_force_n',31),('maximum_interface_moment_nm',34)]:
                v=getattr(m,attr)
                v[stage]=max(v[stage],float(np.max(np.linalg.norm(x[:,i:i+3],axis=1))))
            q=np.empty((len(x),8));dq=np.empty_like(q)
            q[:,p.robot_qpos_indices]=x[:,13:19];q[:,p.human_qpos_indices]=x[:,25:27]
            dq[:,p.robot_dof_indices]=x[:,19:25];dq[:,p.human_dof_indices]=x[:,27:29]
            for i,row in enumerate(x):
                t=self.native_clocks[i]
                w.native_states.append(dict(time_s=row[0],host_step_start_ns=int(t[1]),host_step_finish_ns=int(t[2]),
                    qpos_evaluation_only=q[i],qvel_evaluation_only=dq[i],command_torque_nm=row[7:13],command_id=int(row[1]),
                    contact_pairs_evaluation_only=()))
        np.save(out/'native_clocks.npy',self.native_clocks[:self.trace_size])
        np.savez_compressed(out/'interfaces.npz',interface=x[:,37:59],robot_acc=x[:,59:65])

    def verify_span(self,count):
        w=self.w;r=verify_active(w)
        require(not self.slot.revoked and not self.slot.unknown and r['effect_step']+r['native_steps']==w.steps
                and 0<count<=20-r['native_steps'],'WATCHDOG')
        if w.active_receipt_index!=self.first:
            require(self.guard.fast[-1].get('written') and r['receipt_index']==self.guard.fast[-1]['predecessor']+1==self.slot.last+1
                    and r['start_physics_s']==self.guard.fast[-1]['time'] and r['supervisor_mode']=='TRACK'
                    and np.array_equal(r['command_torque_nm'],self.guard.fast[-1]['torque']),'WATCHDOG_ACK')
        require(w.active and w.stop_check is None,'OWNER_MUST_BE_EXCLUSIVE')
        end=w.steps+count
        ph=w.phase_records[-1]
        start=self.rep_k if self.terminal<0 else self.terminal
        limit=6000 if self.terminal<0 else self.next_k-self.terminal
        require(ph['start_physics_s']==self.resources.witness[start] and ph['limit_s']==limit*.005 and
                end<=self.step(start+limit) and end<=69680+20*self.resources.limit,'PHASE_LIMIT')
        return r

    def plan_for(self,f,phase):
        p=self.actual;v=self.frozen
        self.at_sample.time=f.t;v.data=self.at_sample
        for a in ('last_joint_torque','last_unclipped_joint_torque','last_force','last_moment'):
            setattr(v,a,getattr(p,a))
        self.ref_hist.clock=lambda:self.at_sample.time
        self.d['plant']=v
        self.event['dispatch_ns']=now()
        self.begin_motion(self.m)
        return self._scientific_plan_for(f,phase)

    def _scientific_plan_for(self,f,phase):
        k=f.k;u=self.up;p=u.p
        if self.terminal>=0:
            require(p.valid(k) and p.phase is phase is upper.RET and p.kind=='rest'
                    and p.source<=k and u.job is None,'SUPPORT_LEASE')
            self.event['planned_ns']=now()
            return p,lab.jet(p.x(k))
        j=u.job
        if j and j.b==k:
            p=self.activate(j,p,phase,f)
        if u.job and u.job.phase is upper.HOLD and phase is upper.RET:
            # Revoke pending static-only HOLD request. Drain that one packet before
            # handing the new phase to the same worker. Nothing executes on its result.
            old=u.job
            require(old.rest and old.b>k and self.clock.evidence==k,'HOLD_CANCEL')
            u.closed.append(dict(source=old.f.k,idx=old.idx,b=old.b,k=k,why='RETURN_CHANGED',at=now()))
            if old.plan is None:require(u.collect(old,now()+5_000_000_000),'DRAIN')
            upper.close_job(u.proc,old)
            u.job=planner.launch_remote(u.proc,p,f,old.b,phase,k,f.capture,False)
        elif u.job and u.job.phase is upper.OUT and phase is upper.HOLD:
            u.submit(f,phase,self.clock.evidence,[f.capture])
        else:
            target=(p.lease.end-self.start)//20
            lead=min(getattr(self,'lead',9),target-p.begin-1)
            if k==target-lead:
                require(u.job is None and self.step(target)==p.lease.end,'LAUNCH_GRID')
                u.job=planner.launch_remote(u.proc,p,f,target,phase,self.clock.evidence,f.capture,False)
        j=u.job
        if j and not j.plan and not getattr(self,'collect_after_offer',False):u.collect(j,now())
        require(p.valid(k) and p.phase is p.s.candidate.phase and p.source<=k,'PLAN_EXPIRY')
        ref=lab.jet(p.x(k))
        if phase is not p.phase:
            # At a final source cell only the current 5 ms source lease is requested.
            require(revised.overlap(p,f,phase,self.clock.evidence,ref) or
               ((p.phase,phase) in ((upper.OUT,upper.HOLD),(upper.HOLD,upper.RET)) and p.valid(k)
                and self.clock.evidence is not None and self.clock.evidence<=k and (p.kind=='rest' or (k-p.begin)*.005>=p.s.duration_s)
                and not np.any(ref[1:]) and rt.in_original_terminal_box(lab.spec,ref[0],upper.go)
                and np.array_equal(lab.jet(p.x(k+1)),ref)),'PHASE_MISMATCH')
        self.event['planned_ns']=now()
        return p,ref

    def previous_ready(self,f,p):
        if f.k<2:return False
        w=self.w;cur=w.applied_commands[-1];prev=w.applied_commands[-2]
        if cur.get('lease_sha')!=p.s.digest or cur['supervisor_mode']!='TRACK':return False
        goal=lab.spec.start_return_target_rad if self.clock.st.phase==upper.RET else upper.go
        # Validate the most recent COMPLETED receipt, while tracking the exact in-flight terminal jet.
        elapsed=(f.k-p.begin)*.005-self.m*.00025
        if p.kind=='rest' and getattr(self,'rest_id',None)==(p.phase,p.s.digest):
            elapsed=f.t-self.rest_since
        wrap=Box(schedule=p.s,elapsed=lambda _:elapsed)
        return normal_endpoint_ready(wrap,f.t,prev,lab.spec,goal,p.kind=='rest' or p.phase is upper.HOLD or p.s.duration_s<=.050) and all(
                np.array_equal(prev[k],cur[k]) for k in ('q_ref_rad','dq_ref_rad_s','stage1g_reference_acceleration_rad_s2'))

    def read_clock(self,f,p):
        state=self.clock.st
        dt=0 if f.k==self.rep_k else f.t-self.prev.t
        z=f.obs.as_array()
        valid=self.w.sampled_estimates[-2:]
        prop=self.clock.clock.transition(lab.spec,state,z[:2],z[2:],dt,sample_time_s=f.t,
                physical_time_s=f.t,captured_samples=valid,ddq_rad_s2=f.slow,acceleration_authority_valid=True,abort_reason=None)
        ready=self.previous_ready(f,p)
        if prop.phase is upper.TP.COMPLETE:
            projection=rt.causal_return_projection(lab.spec,z,f.fast,f.slow,fast_valid=True,slow_valid=True,
                        aligned=True,source_age_s=0.,horizon_s=.010)
            projection.update(source_sample_time_s=f.t,source_capture_ns=f.capture,reference_ready=ready,
                              belief_sequence=351,observation_model_version=f.obs.human_model_version)
            ready=ready and projection['ready']
        st=study.reference_transition(lab.spec,state,prop,dt,ready,continuous_hold=True)
        self.decisions.append(dict(k=f.k,t=f.t,old=state.phase.value,candidate=prop.phase.value,phase=st.phase.value,
            receipt_ready=ready,hold=st.hold_elapsed_s,elapsed=st.phase_elapsed_s,receipt=self.w.active_receipt_index))
        if st.phase is upper.TP.ABORTED:raise ValueError(st.abort_reason)
        if st.phase is upper.TP.COMPLETE:
            ready_ns=now()
            scope=self.w if self.rep==self.resources.total else CommitScope(self.w)
            record=commit_return(scope,projection,phase_elapsed_at_boundary_s=state.phase_elapsed_s+dt,
                 boundary_physics_s=f.t,phase_timeout_s=lab.spec.phase_timeout_s,task_start_s=self.rep_t,task_timeout_s=30.,inspect_sample=None)
            require(record['action']=='COMPLETE','RETURN_COMMIT')
            require(not scope.active and scope.end_ns==record['final_host_ns'],'COMMIT_SCOPE')
            self.complete_rep(f,p,projection,record,ready_ns)
        elif st.phase is not state.phase:
            self.changes.append(dict(event='PHASE_CHANGE',old=state.phase.value,new=st.phase.value,time_s=f.t,k=f.k))
            self.d['task_phase_version']+=1
            self.d['stage1g_phase']=st.phase
            if not getattr(self,'quiet',False):print('phase',self.changes[-1],flush=True)
        self.clock.st=st
        if st.phase is not p.phase and self.clock.evidence is None:self.clock.evidence=f.k
        if st.phase is p.phase:self.clock.evidence=None
        return st.phase

    def trace(self,f,ref):
        w=self.w;o=f.obs;it=f.it;m=f.meas;t=w.latest_truth;state=o.as_array()
        cl=self.loc['clearance']
        clearance=float(cl.evaluate(state[:2]))
        sleeve=float(cl.envelope.measured_sleeve_gap(it.human_position_world_m,it.human_rotation_world))
        self.history.append(dict(time_s=f.t,source_s=o.sample_timestamp_s,capture=f.capture,task_elapsed_s=f.t-self.start_t,
            phase=self.clock.st.phase.value,reference_q_rad=ref[0],reference_dq_rad_s=ref[1],reference_ddq_rad_s2=ref[2],
            estimated_state=state,measured_force_n=it.measured_force_world_n,measured_moment_nm=it.measured_moment_world_nm,
            observed_acceleration_rad_s2=f.slow,fast_accel=f.fast,FAST_valid=True,Human20ms_valid=True,
            clearance_m=clearance,sleeve_gap_m=sleeve,evaluation_only_human_state=np.r_[t.human_q_rad,t.human_dq_rad_s],
            evaluation_only_contact=rt._active_contact_pairs(self.plant),robot_q_rad=m.robot_q_rad,robot_dq_rad_s=m.robot_dq_rad_s))
        elapsed=rep_grid.local_time(f.k,self.rep_k,f.t,self.rep_t,self.resources.witness)
        require(clearance>=0 and (self.terminal>=0 or (f.k-self.rep_k<6000 and elapsed<30.-1e-10)) and np.linalg.norm(it.measured_force_world_n)<=self.loc['config']['cuff_force_limit_n']
          and np.linalg.norm(it.measured_moment_world_nm)<=self.loc['config']['cuff_moment_limit_nm']
          and not rt.task_limit_violation(lab.spec,state[:2],state[2:],f.slow,acceleration_authority_valid=True),'STATE_LIMIT')

    def admit(self,cmd,mode,same,unsat,geom):
        self.event.update(d5_ns=now(),d5_cpu_end=cpu())
        require(mode=='TRACK' and same and unsat and geom and geom['feasible'],'FEEDBACK_OR_GEOMETRY')
        p,f=self.plan,self.f
        y,z,b=self.core.consume(cmd)
        self.predictions.append((y,z,b))
        permit=Permit(self.txn.parent,self.txn.step,self.txn.step+self.m,p.lease,cmd,self.ref.tobytes(),signature(cmd),p,self.phase)
        self.slot.publish(permit)
        self.event.update(candidate_ns=now(),candidate_cpu=cpu())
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

    def install(self):
        w=self.w;before=w.next_control_tick
        def after():
            require(self.slot.unknown,'NO_WRITER')
            self.confirm_after_history()
            before()
        w.next_control_tick=after
