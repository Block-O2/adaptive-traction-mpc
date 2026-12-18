"""Boot and recovery with the same simulation, same feedback, bounded native kernel.
No thread writing to a model concurrently. Real epoch captured by the original session.
"""
from bounded import *
import span
from resource import getrusage,RUSAGE_THREAD
from contextlib import contextmanager
class Prefix:
    def __init__(self,m,mode,lib,init=None):
        self.m=m;self.lib=lib;self.mode=mode
        self.pace=mode!='science';self.strict=mode=='enforce'
        self.clock=np.empty((70000,3),np.int64);self.rec=np.empty((70000,65))
        self.events=[];self.failed=None;self.entered=False
        self.offset=None;self.init=init;self.loaded=False
        self.live=False;self.global_source=True;self.has_stage=False
        self.no_after=False
        self.direct=direct_apply(m)
    def boot(self,w,runtime):
        self.w=w;self.p=p=runtime['plant']
        self.watcher=span.initial(p)
        self.engine=Engine(self.lib,self.watcher,p,self.rec,self.clock,False)
        self.hcount=len(p.interface_history)
        self.started=now()
    def deadline(self,step):
        return self.E+step*H
    def reject(self,name):
        t=now()
        if self.failed is None:self.failed=dict(failure=name,n=self.w.steps,at=t)
        self.e.update(error=name,at_ns=t)
        if self.strict:raise Miss(name)
    def before_sample(self,w):
        require(not self.engine.active and w.steps%20==0,'PREFIX_SAMPLE')
        if not w.steps:
            self.E=w.epoch_ns
            require(not self.events and w.applied_commands[0]['origin']=='offline validated support continuing into active epoch'
                  and w.applied_commands[0]['applied'] and not w.active_receipt_index,'STARTUP_SUPPORT')
            run9.index_fresh(w)
        if self.pace:until(self.deadline(w.steps))
        self.e=dict(s=w.steps,stage=w.phase_records[-1]['phase'],nominal=self.deadline(w.steps),
                 old=w.active_receipt_index,deadline=self.deadline(w.steps+self.m),start=now(),cpu=cpu())
        self.events.append(self.e)
    def after_sample(self,w):
        e=self.e
        e.update(source_ns=w.samples[-1]['source_capture_ns'],after_ns=now())
        require(w.samples[-1]['sample_time_s']==w.plant.data.time and
                (not self.pace or e['source_ns']>=e['nominal']),'FUTURE_SOURCE')
    def integrate(self,count):
        w=self.w;u=self.engine;p=self.p;r=verify_active(w);i=w.steps
        end=(i+count)*.00025
        ph=w.phase_records[-1]
        require(end<=47.420+1e-10 and end<=ph['start_physics_s']+ph['limit_s']+1e-10 and w.active and
               not w.stop_check and not w.limit_violations and not getattr(w,'owner_revoked',False),'PREFIX_PHASE')
        require(r['native_steps']+count<=20 and r['applied'] and
            r.get('effect_step',0)+r['native_steps']==i,'PREFIX_OWNER')
        u.begin(w.active_receipt_index,r['command_torque_nm'],count,20-r['native_steps'],i,self.deadline(i) if self.pace else 0)
        try:t=u.join()
        finally:
            w.steps+=u.block.done;r['native_steps']+=u.block.done;r['end_physics_s']=p.data.time
        require(t[-1,0]==p.data.time and w.steps==i+count,'PREFIX_STEP')
        p._interface_value=span.interface(t[-1]);p._native_tuple=None
        # Store evidence at each step inside the native routine and aggregate
        # these exact values when the session ends. There were no contacts:
        # the native guard rejects on the first contact or ROM departure.
        if w.steps%20==0 and self.m!=20:w.capture()
    def prepare(self,w,c,source):
        row=self.e;row.update(ready_ns=now(),ready_cpu=cpu(),stage=w.phase_records[-1]['phase'])
        require(w.steps==row['s'] and row['old']==w.active_receipt_index and
                self.p.data.time==source and w.steps%20==0,'PREFIX_SOURCE')
        if self.pace and row['ready_ns']>row['deadline']:self.reject('CONTROLLER_LATE')
        self.integrate(self.m)
        row.update(parent_end=int(self.clock[w.steps-1,2]),arrived_ns=now())
        require(w.applied_commands[-1]['native_steps']==(self.m if not row['old'] else 20),'PREFIX_COVERAGE')
        r=native_prepare(w,c,source_sample_time_s=source)
        r.update(effect_step=w.steps,source_step=row['s'],parent=row['old'])
        row.update(prepared_ns=now())
        if self.strict:
            r['prepared_at_ns']=r.pop('effective_activation_ns')
            r['effective_activation_ns']=None
        return r
    def apply(self,w,c,write,commit,prepared,kw):
        e=self.e
        require(0<=w.active_receipt_index==e['old'] and w.steps==e['s']+self.m and
                w.active and not w.limit_violations and not self.engine.active,'PREFIX_APPLY')
        # The execution-phase sensor for the TASK guard learns from recovery.
        # Its window is aligned to the *old* input up to this edge.
        prev=w.runtime['last_command']
        def act():
            e['prewrite_ns']=now()
            if self.pace:
                until(e['deadline']-H+1)
                if now()>e['deadline']:self.reject('NO_NATIVE_WRITE_WINDOW')
            e['writer_ns']=now()
            write()
            A=now();e['available_ns']=A
            require(np.array_equal(self.p.data.ctrl[self.p.actuator_ids],c.joint_torque_command_nm),'PREFIX_WRITER')
            if self.pace:
                n,q=ceil_grid(self.E,A,w.steps)
                e.update(target=n,quantization_ns=q)
                if n!=w.steps or not 0<=q<=H:self.reject('NO_CONTINUOUS_COVERAGE')
        def ack(r):
            if self.strict:
                r.update(actual_command_available_ns=e['available_ns'],effective_activation_ns=e['deadline'],
                     conservative_activation_ns=e['deadline'],availability_target_step=w.steps,
                     quantization_delay_ns=e['quantization_ns'],host_write_minus_effective_grid_ns=e['available_ns']-e['deadline'],
                     clock_version='CAUSAL_CEIL_GRID_WRITE_ONCE',
                     sensor_age_at_apply_ms=1e-6*(e['deadline']-e['source_ns']))
            if commit:commit(r)
        ans=self.direct(w,c,act,commit=ack,prepared=prepared,**kw)
        e.update(ack_ns=now(),active=w.active_receipt_index)
        if self.pace and e['ack_ns']>e['deadline']:
            e['internal_ack_late_ns']=e['ack_ns']-e['deadline']
            if not getattr(self,'c1b',False):self.reject('PREFIX_ACK_LATE')
        require(w.active_receipt_index==e['old']+1 and w.applied_commands[-1]['applied'],'PREFIX_ACK')
        if e['stage']!='COMMISSIONING':
            if self.pace:until(e['deadline'])
            if not hasattr(w,'veto'):w.veto=Boundary(w)
            # Read-only prior command parameter, never overwrite last_command.
            self.read_veto(w.veto,w,prev)
            e['veto_ns']=now()
        return ans
    def prepare_veto(self):
        src=textwrap.dedent(inspect.getsource(Boundary.read))
        assert src.count("c=d['last_command']")==1
        src=src.replace('def read(self,w):','def read(self,w,prev):').replace("c=d['last_command']","c=prev")
        ns=dict(Boundary.read.__globals__)
        exec(compile(src,'<prior input at execution phase>','exec'),ns)
        self.read_veto=ns['read']
    def after(self,w):
        e=self.e
        require(w.active and w.steps%20==self.m%20 and w.active_receipt_index==e['active'],'AFTER_WRITE')
        if self.m!=20:self.integrate(20-self.m)
        else:w.capture()
        e.update(end=now(),cpu_end=cpu())
    @contextmanager
    def install(self):
        ctl=self;self.prepare_veto()
        cap=W.capture;orig=W.__init__
        def init(w,runtime,*a,**kw):
            ctl.boot(w,runtime)
            orig(w,runtime,*a,**kw)
        def capture(w,*,initial=False):
            if ctl.entered:return cap(w,initial=initial)
            ctl.before_sample(w)
            result=cap(w,initial=initial)
            ctl.after_sample(w)
            return result
        def action(w,c,write,*,commit=None,prepared=None,**kw):
            return ctl.apply(w,c,write,commit,prepared,kw)
        def fresh(w,c,*,source_sample_time_s):
            return ctl.prepare(w,c,source_sample_time_s)
        def nexttick(w):ctl.after(w)
        with patch.object(W,'__init__',init),patch.object(W,'capture',capture),patch.object(W,'apply',action),patch.object(W,'prepare_apply',fresh),patch.object(W,'next_control_tick',nexttick):
            yield
    def collect(self):
        if self.loaded or not hasattr(self,'E'):return
        self.loaded=True;w=self.w;n=self.length;p=self.p
        self.engine.close()
        x=self.rec[:n]
        rows=[];h=[];guard=w.runtime.get('true_physics_monitor')
        require(n==0 or self.engine.block.result==0,'PREFIX_FAILED_INTEGRATION')
        q=np.empty((n,8));dq=np.empty_like(q)
        q[:,p.robot_qpos_indices]=x[:,13:19];q[:,p.human_qpos_indices]=x[:,25:27]
        dq[:,p.robot_dof_indices]=x[:,19:25];dq[:,p.human_dof_indices]=x[:,27:29]
        for j,r in enumerate(x):
            rows.append(dict(time_s=r[0],host_step_start_ns=int(self.clock[j,1]),host_step_finish_ns=int(self.clock[j,2]),
                        qpos_evaluation_only=q[j],qvel_evaluation_only=dq[j],command_torque_nm=r[7:13],command_id=int(r[1]),contact_pairs_evaluation_only=()))
            h.append(dict(time_s=r[0],translation_m=r[37:40].copy(),rotation_rad=r[43:46].copy()))
        w.native_states[:0]=rows
        # Preserve any history accumulated by the startup support outside the epoch.
        # p.observe() recorded samples at s and at e during prefix control.
        # Native rows were collected in a separate order-preserving buffer.
        # Match *all* shared time points bytewise before coalescing duplicates.
        # Do not prepend dense rows to a sparse copy of that same time span.
        z=p.interface_history
        top=self.hcount
        end=float(x[-1,0]) if n else 0.
        while top<len(z) and z[top]['time_s']<=end:top+=1
        observed=z[self.hcount:top]
        ts=np.array([a['time_s'] for a in observed])
        ids=np.searchsorted(x[:,0],ts)
        require(len(observed)==0 or (ids[-1]<n and np.array_equal(x[ids,0],ts)
                 and np.all(np.diff(ids)>0)),'INTERFACE_TIME')
        if len(observed):
            delta=np.array([a['translation_m'] for a in observed])
            rot=np.array([a['rotation_rad'] for a in observed])
            np.savez_compressed(out/'front_refresh.npz',idx=ids,stamp=ts,delta=delta,rotation=rot,
                native_xyz=x[ids,37:40],native_rot=x[ids,43:46])
            require(np.array_equal(delta,x[ids,37:40]) and np.array_equal(rot,x[ids,43:46]),'INTERFACE_FIELDS')
        z[self.hcount:top]=h
        history_time=np.array([a['time_s'] for a in z])
        require(np.all(np.diff(history_time)>0) and len(z)==self.hcount+w.steps and
               history_time[-1]==p.data.time,'ORDERED_INTERFACE')
        np.save(out/'history_time.npy',history_time)
        store('prefix_samples.json',dict(sparse=len(observed),new_native=n,
             initial=self.hcount,world=w.steps,result=len(z),equal=True))
        for i,ph in enumerate(w.phase_records):
            stage=ph['phase']
            if stage=='TASK':break
            l=int(round(ph['start_physics_s']/.00025))
            y=x[l:min(n,int(round(ph.get('end_physics_s',n*.00025)/.00025)))]
            if not len(y):continue
            guard.minimum_clearance_m[stage]=min(guard.minimum_clearance_m[stage],float(min(y[:,3])))
            guard.step_count[stage]+=len(y);guard.interface_load_observation_count[stage]+=len(y)
            for key,a in [('maximum_interface_force_n',31),('maximum_interface_moment_nm',34)]:
                g=getattr(guard,key);g[stage]=max(g[stage],float(np.max(np.linalg.norm(y[:,a:a+3],axis=1))))
        store('front_monitor.json',guard.record())
    def save(self):
        if not hasattr(self,'E'):return
        n=self.length if hasattr(self,'length') else self.w.steps
        table('front.csv',self.events)
        store('front.json',dict(m=self.m,mode=self.mode,epoch=self.E,error=self.failed,task=self.entered,n=n,
               applied=(self.events[-1]['old'] if self.entered else self.w.active_receipt_index),
               active_at_session_end=self.w.active_receipt_index,rc=self.engine.block.result,monitor='native_all_steps'))
        np.save(out/'front_time.npy',self.clock[:n])
        if self.engine.block.result==0:
            np.savez_compressed(out/'front.npz',data=self.rec[:n,:37])
    def handoff(self,loc):
        self.entered=True;self.length=self.w.steps
        self.events[-1]['handoff_ns']=now()
        self.collect()
        return verify_prefix(loc,self.m)
    def run(self,callback=None):
        try:
            with self.install():
                try:start(callback or self.handoff)
                except Miss as ex:print('DENIED',str(ex),self.failed)
        finally:
            self.save()
            if not self.entered and hasattr(self,'E'):
                if not hasattr(self,'length'):self.length=self.w.steps
                if self.engine.block.result==0:self.collect()
if __name__=='__main__':
    m=int(sys.argv[1])
    a=Prefix(m,sys.argv[2],build_span())
    a.run()
