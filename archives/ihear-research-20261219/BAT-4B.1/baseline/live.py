"""Actual isolated scientific session. Inputs only come from this run and its one worker."""
from seam import *
from time_adapter import commit_return
from light_drive import normal_endpoint_ready
from collections import Counter
class Scientific(Session):
    def __init__(self,loc,m):
        super().__init__(loc,m)
        self.install();self.history=[];self.changes=[];self.decisions=[];self.provenance=[]
        self.active=None;self.eligible=False;self.status='RUNNING';self.reason=''
        self.start_t=self.plant.data.time
        self.w.runtime['stage1g_phase']=upper.OUT
        if not getattr(getattr(self,'resources',None),'native_entry',False):self.guard.physical()
        self.d['task_phase_version']=0
    def confirm_after_history(self):
        super().confirm_after_history()
        r=self.w.applied_commands[-1]
        key=(self.plan.phase,self.plan.s.digest) if self.plan.kind=='rest' else None
        if getattr(self,'rest_id',None)!=key:self.rest_since=r['start_physics_s']
        self.rest_id=key
        r.update(stage1g_reference_schedule_digest=self.plan.s.digest,stage1g_reference_acceleration_rad_s2=self.ref[2].copy())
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
        dt=0 if self.prev is None else f.t-self.prev.t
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
            record=commit_return(self.w,projection,phase_elapsed_at_boundary_s=state.phase_elapsed_s+dt,
                 boundary_physics_s=f.t,phase_timeout_s=lab.spec.phase_timeout_s,task_start_s=self.start_t,task_timeout_s=30.,inspect_sample=None)
            store('completion.json',dict(projection=projection,commit=record))
            require(record['action']=='COMPLETE','RETURN_COMMIT')
        elif st.phase is not state.phase:
            self.changes.append(dict(event='PHASE_CHANGE',old=state.phase.value,new=st.phase.value,time_s=f.t,k=f.k))
            self.d['task_phase_version']+=1
            self.d['stage1g_phase']=st.phase
            if not getattr(self,'quiet',False):print('phase',self.changes[-1],flush=True)
        self.clock.st=st
        if st.phase is not p.phase and self.clock.evidence is None:self.clock.evidence=f.k
        if st.phase is p.phase:self.clock.evidence=None
        return st.phase
    def activate(self,j,p,phase,f):
        require(j.b==f.k and j.base is p and self.up.job is j,'FORK')
        self.eligibility(p)
        if not j.plan:
            require(self.up.collect(j,now()+5_000_000_000),'WORKER')
        q=j.plan
        require(revised.allowed(j,p,q,f.k-1,phase is q.phase) and policy.source_age(p,q,f.k-1)=='OK','PLAN_ACCEPT')
        self.provenance.append(dict(k=f.k,source=j.f.k,idx=j.idx,phase=j.phase.value,kind=q.kind,origin=q.origin,
            origin_digest=q.row['origin_digest'],digest=q.s.digest,**rest7.times(j)))
        self.sealed=j.sealed_version
        self.up.advance(j)
        if p.phase is not q.phase:self.clock.evidence=None
        return q
    def plan_for(self,f,phase):
        k=f.k;u=self.up;p=u.p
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
            u.job=rest7.launch_remote(u.proc,p,f,old.b,phase,k,f.capture,False)
        elif u.job and u.job.phase is upper.OUT and phase is upper.HOLD:
            u.submit(f,phase,self.clock.evidence,[f.capture])
        else:
            target=(p.lease.end-self.start)//20
            lead=min(getattr(self,'lead',9),target-p.begin-1)
            if k==target-lead:
                require(u.job is None and self.step(target)==p.lease.end,'LAUNCH_GRID')
                u.job=rest7.launch_remote(u.proc,p,f,target,phase,self.clock.evidence,f.capture,False)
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
        require(clearance>=0 and f.t-self.start_t<30.-1e-10 and np.linalg.norm(it.measured_force_world_n)<=self.loc['config']['cuff_force_limit_n']
          and np.linalg.norm(it.measured_moment_world_nm)<=self.loc['config']['cuff_moment_limit_nm']
          and not rt.task_limit_violation(lab.spec,state[:2],state[2:],f.slow,acceleration_authority_valid=True),'STATE_LIMIT')
    def run(self,proc,ticks):
        for k in range(ticks+1):
            self.begin=now()
            speed.begin_frame()
            f=self.frame(k)
            if k==0:
                p=self.entry(f)
                self.up=rest7.Pipeline(proc,p)
            p=self.up.p
            self.trace(f,lab.jet(p.x(k)))
            phase=self.read_clock(f,p)
            if phase is upper.TP.COMPLETE or k==ticks:
                self.status='COMPLETE' if phase is upper.TP.COMPLETE else 'PREFIX_COMPLETE'
                self.w.active=False
                self.slot.revoke()
                self.w.applied_commands[-1].update(cancelled_tail=self.m,world_end=self.w.steps)
                break
            p,ref=self.plan_for(f,phase)
            self.ready(p,f,phase,ref)
            speed.end_frame()
            if (k<2 or k%250==0) and not getattr(self,'quiet',False):print('progress',k,self.w.steps,self.w.active_receipt_index,self.phase.value,p.kind,f.obs.as_array(),flush=True)
        self.audit()
    def audit(self):
        a=self.w.applied_commands[self.first:]
        n=len(self.frames);L=np.array(self.guard.native)
        require(len(L)==20*n+1 and n+1==len(self.history)==len(a),'HISTORY_COUNT')
        require(not self.slot.unknown and not self.w.limit_violations,'TAIL')
        ids=self.first+np.maximum(0,(np.arange(20*n)-self.m)//20+1)
        require(np.array_equal(ids,L[1:,1]),'STEP_OWNER')
        require(np.array_equal(np.array([x['command_torque_nm'] for x in a])[ids-self.first],L[1:,7:13]),'ACTUAL_INPUT')
        for i,(f,ref,c,info) in enumerate(self.frames):
            r=a[i+1];e=self.events[i];h=self.history[i+1]
            require(r['effect_step']==self.step(i)+self.m and r['parent']==a[i]['receipt_index']
                  and r['native_steps']==(20 if i+1<n else 20-self.m)
                  and np.array_equal(c.joint_torque_command_nm,r['command_torque_nm'])
                  and r['start_physics_s']==a[i]['end_physics_s'] and h['time_s']==L[(i+1)*20,0]
                  and np.array_equal(h['evaluation_only_human_state'],L[(i+1)*20,25:29])
                  and f.capture<e['candidate_ns']<=e['available_ns']<=e['apply_ns']<=e['ack_ns'],'CHAIN')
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
    def save(self):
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
def drive(loc,m,ticks,cls=Scientific):
    verify_prefix(loc,m)
    rest7.Pipeline.remote=True;rest7.Pipeline.check=False;rest7.channel.solve=rest7.dispatch
    bind_grid(loc['runtime']['wall_session'].steps)
    proc=stream8.Fixed(out.name)
    a=None
    try:
        os.sched_setaffinity(0,{int(os.environ['CPU_PAIR'].split(',')[0])})
        stream8.apply_arm(5)
        a=cls(loc,m)
        a.run(proc,ticks)
    except BaseException as ex:
        if a is not None:
            a.reason=str(ex);a.status='FAILED';a.slot.revoke()
            store('fault.json',dict(step=a.w.steps,error=str(ex),state=a.plant.data.time,unknown=a.slot.unknown,
                    trace=traceback.format_exc(),history=a.d.get('last_execution_attempt')))
        raise
    finally:
        speed.end_frame()
        stream8.apply_arm(0)
        proc.close()
        if a is not None:
            print('result',a.status,a.reason,a.w.steps,flush=True)
            a.save()
if __name__=='__main__':
    m,ticks=map(int,sys.argv[1:3])
    with shifted(m):start(lambda loc:drive(loc,m,ticks))
