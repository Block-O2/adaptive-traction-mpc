"""Run only the parent's irrevocable prefix concurrently with the sensor-facing computation.
Only a time/actuator snapshot is exposed to the feedback computation. No physical
read is permitted until the worker has returned the one actual MuJoCo model.
"""
from fastprefix import *
class ParallelFront(Prefix):
    def boot(self,w,runtime):
        super().boot(w,runtime)
        p=self.p
        self.view=copy.copy(p);self.view.data=Box(time=0.)
        self.view.apply_executable_command=p.apply_executable_command
        self.engine=Engine(self.lib,self.watcher,p,self.rec,self.clock,True)
        self.joined=0;self.issued=0
    def begin(self,d,count):
        w=self.w;p=self.p;r=verify_active(w);i=w.steps
        end=(i+count)*.00025;ph=w.phase_records[-1]
        require(end<=47.420+1e-10 and end<=ph['start_physics_s']+ph['limit_s']+1e-10 and w.active and
               not w.stop_check and not w.limit_violations and not getattr(w,'owner_revoked',False),'PREFIX_PHASE')
        require(w.runtime is d and self.e['s']==i and i%20==0 and r['native_steps']+count<=20 and r['applied'] and
            r.get('effect_step',0)+r['native_steps']==i,'PREFIX_OWNER')
        v=self.view;v.data=Box(time=p.data.time)
        for field in ('last_joint_torque','last_unclipped_joint_torque','last_force','last_moment'):
            setattr(v,field,getattr(p,field))
        self.h=d['contract'].reference_motion_history
        self.hclock=self.h.clock;self.h.clock=lambda:v.data.time
        d['plant']=w.plant=v
        self.e['dispatch_ns']=now();self.issued+=1
        self.engine.begin(w.active_receipt_index,r['command_torque_nm'],count,20-r['native_steps'],i,self.deadline(i) if self.pace else 0)
    def finish(self):
        w=self.w;p=self.p;u=self.engine;r=w.applied_commands[w.active_receipt_index]
        try:t=u.join()
        finally:
            w.steps+=u.block.done;r['native_steps']+=u.block.done;r['end_physics_s']=p.data.time
            w.plant=w.runtime['plant']=p;self.h.clock=self.hclock;self.view.data=p.data
        require(t[-1,0]==p.data.time and u.idx+len(t)==w.steps,'PREFIX_STEP')
        p._interface_value=span.interface(t[-1]);p._native_tuple=None
        self.e['returned_ns']=now();self.joined+=1
    def after(self,w):
        # _execute_interval also reads its local plant after commit to audit the
        # newly applied torque. Publish the real input there before that read.
        for field in ('last_joint_torque','last_unclipped_joint_torque','last_force','last_moment'):
            setattr(self.view,field,getattr(self.p,field))
        super().after(w)
    def prepare(self,w,c,source):
        if not self.engine.active:return super().prepare(w,c,source)
        row=self.e;row.update(ready_ns=now(),ready_cpu=cpu(),stage=w.phase_records[-1]['phase'])
        require(w.steps==row['s'] and row['old']==w.active_receipt_index and
                self.view.data.time==source and w.steps%20==0,'PREFIX_SOURCE')
        self.finish()
        row.update(parent_end=int(self.clock[w.steps-1,2]),arrived_ns=now())
        require(w.applied_commands[-1]['native_steps']==(self.m if not row['old'] else 20),'PREFIX_COVERAGE')
        if self.pace and row['ready_ns']>row['deadline']:self.reject('CONTROLLER_LATE')
        r=native_prepare(w,c,source_sample_time_s=source)
        r.update(effect_step=w.steps,source_step=row['s'],parent=row['old'])
        row.update(prepared_ns=now())
        if self.strict:
            r['prepared_at_ns']=r.pop('effective_activation_ns')
            r['effective_activation_ns']=None
        return r
    @contextmanager
    def install(self):
        execute=rt._execute_interval
        ctl=self
        def call(d,**kw):
            if not kw['actuation_enabled'] or (d.get('activation_validator') is not None and not getattr(ctl,'prechecked',False)) or d.get('suffix_splice_apply_guard'):
                return execute(d,**kw)
            ctl.begin(d,ctl.m)
            try:
                v=execute(d,**kw)
                require(not ctl.engine.active and np.array_equal(d['last_execution_attempt']['last_actual_robot_tau_nm'],v[0].joint_torque_command_nm),'UNCONSUMED_MOTION_OR_TRACE')
                return v
            finally:
                if ctl.engine.active:ctl.finish()
        assert rt._run_executed_case.__globals__['_execute_interval'] is execute
        assert rt._run_dev_a_active_recovery.__globals__['_execute_interval'] is execute
        with super().install(),patch.object(rt,'_execute_interval',call):
            yield
    def save(self):
        if hasattr(self,'engine'):self.engine.close()
        return super().save()
if __name__=='__main__':
    a=ParallelFront(int(sys.argv[1]),sys.argv[2],build_span())
    a.run()
