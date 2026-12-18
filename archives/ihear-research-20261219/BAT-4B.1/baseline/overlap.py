"""Overlap only the irrevocable parent's remaining native steps with measured feedback.

The controller has a sensor-only plant view until join. Only one mjData is
ever integrated. The next actuator call can only run after that join.
"""
from timed import *
from span import Engine,interface,build_span
import phased
native_prepare=W.prepare_apply
class Overlap(Timed):
    def __init__(self,loc,r):
        super().__init__(loc,r)
        if getattr(r,'retain_lane',False):
            self.native_records,self.native_clocks=r.native_storage
            self.engine=e=r.front.engine
            require(not e.active and e.plant is self.plant and e.key()==e.binding and
                    bytes(e.watch)==bytes(self.watch.data) and e.lane and e.lib is r.lib,'RETAIN_PHYSICAL_OWNER')
            e.rec=self.native_records;e.times=self.native_clocks
        else:
            self.native_records=np.empty((r.limit*20+20,65))
            self.native_clocks=np.empty((r.limit*20+20,3),dtype=np.int64)
            self.engine=Engine(r.lib,self.watch.data,self.plant,self.native_records,self.native_clocks,True)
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
    def verify_span(self,count):
        w=self.w;r=verify_active(w)
        require(not self.slot.revoked and not self.slot.unknown and r['effect_step']+r['native_steps']==w.steps
                and 0<count<=20-r['native_steps'],'WATCHDOG')
        if w.active_receipt_index!=self.first:
            require(self.guard.fast[-1].get('written') and r['receipt_index']==self.guard.fast[-1]['predecessor']+1==self.slot.last+1
                    and r['start_physics_s']==self.guard.fast[-1]['time'] and r['supervisor_mode']=='TRACK'
                    and np.array_equal(r['command_torque_nm'],self.guard.fast[-1]['torque']),'WATCHDOG_ACK')
        require(w.active and w.stop_check is None,'OWNER_MUST_BE_EXCLUSIVE')
        end=(w.steps+count)*.00025
        ph=w.phase_records[-1]
        require(end<=47.420+1e-10 and end<=ph['start_physics_s']+ph['limit_s']+1e-10,'PHASE_LIMIT')
        return r
    def release(self,n):
        return 0
    def begin_motion(self,count):
        w=self.w
        r=self.verify_span(count)
        self.engine.begin(w.active_receipt_index,r['command_torque_nm'],count,20-r['native_steps'],
                          w.steps-self.start,self.release(w.steps))
    def finish_motion(self):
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
        # Capture is kept at s only. Physics, wrench and gap evidence has
        # already been acquired and checked by the native owner on EVERY step.
    def plan_for(self,f,phase):
        p=self.actual;v=self.frozen
        self.at_sample.time=f.t;v.data=self.at_sample
        for a in ('last_joint_torque','last_unclipped_joint_torque','last_force','last_moment'):
            setattr(v,a,getattr(p,a))
        self.ref_hist.clock=lambda:self.at_sample.time
        self.d['plant']=v
        self.event['dispatch_ns']=now()
        self.begin_motion(self.m)
        return super().plan_for(f,phase)
    def arrival(self,c,*,source_sample_time_s):
        w=self.w
        require(self.engine.active and w.steps==self.step(self.f.k)
            and source_sample_time_s==self.f.t and self.slot.item is not None,'SPAN_SOURCE')
        self.event['join_ns']=now()
        self.finish_motion()
        self.event['predecessor_ns']=now()
        require(w.applied_commands[-1]['native_steps']==20 and self.frozen.data is self.actual.data,'PARENT_INTERVAL')
        w.veto.read(w)
        r=native_prepare(w,c,source_sample_time_s=source_sample_time_s)
        r.update(effect_step=w.steps,source_step=w.steps-self.m,parent=w.active_receipt_index)
        return r
    def follow(self):
        require(self.slot.unknown,'NO_WRITER')
        self.confirm_after_history()
        if self.m!=20:
            self.begin_motion(20-self.m)
            self.finish_motion()
        require(not self.w.steps%20,'CAPTURE_PHASE')
        self.event['native_end_ns']=now()
        self.w.capture()
    def materialize(self):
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
    def audit(self):
        self.materialize()
        super().audit()
    def run(self,proc,ticks):
        try:super().run(proc,ticks)
        finally:
            try:
                if self.engine.active:self.finish_motion()
            finally:
                self.engine.close()
                self.materialize()
def setup_parallel(r):
    config(r)
    r.lib=build_span()
if __name__=='__main__':trial(int(sys.argv[1]),int(sys.argv[2]),cls=Overlap,setup=setup_parallel)
