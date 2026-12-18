"""One real parent-side read from commissioning through terminal commit.
No sample is captured before the final native check. No sample is restamped.
"""
from shared_edge import *
from edge_stop import Rejected,private_servo,prepare_edge
capture_original=W.capture

def true_delta(z,command,prev):
    require(np.array_equal(z.robot_joint_torque_command_nm,command.joint_torque_command_nm)
       and np.array_equal(z.command_wrench_world,command.wrench_total_world),'MONITOR_ACTUATOR')
    if prev is not None:
        dt=z.sample_timestamp_s-prev.sample_timestamp_s
        require(abs(dt-.005)<1e-10 and z.robot_joint_torque_slew_valid and
          np.array_equal(z.robot_joint_torque_slew_nm_s,(z.robot_joint_torque_command_nm-prev.robot_joint_torque_command_nm)/dt)
          and np.array_equal(z.command_wrench_slew_world_per_s,(z.command_wrench_world-prev.command_wrench_world)/dt),
          'SLEW_INTERVAL')

class OnePrefix:
    def boot(self,w,d):
        super().boot(w,d)
        require(self.m==20,'UNSHARED_SENSOR_PHASE')
        self.crosscheck='oracle' in sys.argv
        self.nsingle=0;self.extra_reads=0;self.repeat_estimates=0
        self.pending_event=None
    def prepare_veto(self):
        def consume(boundary,w,prev):
            e=self.e
            require(self.pending_event and e['parent_end']<=e['physical_read_ns'] and
              self.pending_event['s']==w.steps==e['s']+20 and boundary is w.veto
              and prev is w.runtime['last_command'] and w.active_receipt_index==e['old'],'NO_OBSERVATION')
            return boundary.last
        self.read_veto=consume
    def sample_parent(self,w,old):
        require(not self.engine.active and self.pending_event is None and self.w is w and
                self.p is w.plant and w.active_receipt_index==self.e['old'] and
                old['native_steps']==20 and (not w.active_receipt_index or
                old['effect_step']+20==w.steps),'SAMPLE_PREDECESSOR')
        parent=self.e;d=w.runtime;p=w.plant;est=d['observer'];a=est.update;original=p.observe
        z0=d['monitor'].latest
        def remember(m,model,**kw):
            o,it=a(m,model,**kw)
            self.measured=m,model,o,it
            return o,it
        def read():
            value=present(p,'human')
            if self.crosscheck:
                same_projection(value,original());self.extra_reads+=1
            return value
        self.before_sample(w)
        try:
            parent['physical_read_ns']=now()
            p.observe=read;est.update=remember
            truth,m=capture_original(w)
            self.after_sample(w)
            self.pending_event=self.e
        finally:
            p.observe=original;est.update=a;self.e=parent
        M,g,o,it=self.measured
        z=d['monitor'].latest
        require(m is M and m is d['measurement_layer'].current and g is d['model'] and
            m.new_sample and o.sample_timestamp_s==m.sample_time_s==z.sample_timestamp_s==
            p.data.time==old['end_physics_s'] and self.pending_event['source_ns']>=parent['parent_end'] and
            np.array_equal(z.robot_joint_torque_command_nm,p.data.ctrl[p.actuator_ids]),'PREFIX_MEASUREMENT')
        if self.crosscheck:true_delta(z,d['last_command'],z0)
        self.nsingle+=1
        parent.update(sampled_parent=w.active_receipt_index,sampled_ns=self.pending_event['source_ns'],
                      sample_end=now(),veto_ns=now())
        w.veto=Box(last=(replace(o,human_model_version='belief_'+str(d.get('model_sequence','prior'))),it,m,z),
                   monitor=d['monitor'])
    def after(self,w):
        e=self.e
        require(w.active and self.pending_event and self.pending_event['s']==w.steps and
                w.active_receipt_index==e['old']+1==e['active'] and
                e['sampled_ns']<=e['permitted_ns']<=e['installed_ns']<=e['ack_ns'] and
                (not self.strict or w.applied_commands[-1]['apply_ns']<=e['deadline']),'PREFIX_EDGE')
        for name in ('last_joint_torque','last_unclipped_joint_torque','last_force','last_moment'):
            setattr(self.view,name,getattr(self.p,name))
        e.update(end=now(),cpu_end=cpu())
        # Keep the ns of actual publication. This updated id identifies the
        # in-flight command, never the parent that generated the measurement.
        self.e=self.pending_event
        self.e.update(sampled_from=e['old'],old=w.active_receipt_index,after_commit_ns=now())
        self.pending_event=None
    def adapt(self,src,g):
        src=super().adapt(src,g)
        r=(out/'recovery_code.txt').read_text()
        a='                    result["succeeded"] = True'
        r=once(r,a,'''                    client.success_edge(runtime,measurement,observation,interface)
'''+a)
        # No model change, time advance or new measurement between the
        # successful recovery observation and the first TASK frame.
        b=r.rindex('    truth, measurement = _capture_boundary(runtime)')
        l=r.index('    final_observation, _ = observer.update(',b)
        j=r.index('    result["end_time_s"]',l)
        r=r[:l]+'''    if result['succeeded']:
        final_observation,_=client.reuse_final(runtime,measurement,target_model)
    else:
'''+textwrap.indent(r[l:j],'    ')+r[j:]
        b=src.rindex('    truth, measurement = _capture_boundary(runtime)')
        l=src.index('    observation, interface = observer.update(',b)
        j=src.index('    state = observation.as_array()',l)
        src=src[:l]+'    observation, interface=client.reuse_final(runtime,measurement,runtime["model"])\n'+src[j:]
        (out/'recovery_code.txt').write_text(r)
        (out/'commission_code.txt').write_text(src)
        exec(compile('from __future__ import annotations\n'+r,'<single sensor recovery>','exec'),g)
        return src
    def success_edge(self,d,m,o,it):
        require(d is self.w.runtime and d['model_sequence']==351 and
                  o.human_model_version=='belief_351' and self.e['s']==self.w.steps,'UNCONFIRMED_EDGE')
        self.passed=m,d['model'],o,it,self.w.steps,self.w.active_receipt_index
    def reuse_final(self,d,m,g):
        mm,gg,o,it,n,idx=self.passed
        require(d is self.w.runtime and m is mm is d['measurement_layer'].current and
          g is gg is d['model'] and d['model_sequence']==351 and d['observer']._last is it and
          n==self.w.steps and idx==self.w.active_receipt_index and m.sample_time_s==o.sample_timestamp_s==self.p.data.time,
          'FRESH_HANDOFF')
        if self.crosscheck:
            a,h=d['observer'].update(m,g,human_model_version='belief_351')
            require(h is it and np.array_equal(a.as_array(),o.as_array()),'HANDOFF_DIFFERENCE')
        self.repeat_estimates+=1
        return o,it
    def save(self):
        super().save()
        if hasattr(self,'nsingle'):
            store('prefix_oneshot.json',dict(reads=self.nsingle,compared=self.extra_reads,late_reuses=self.repeat_estimates))
class SingleFront(OnePrefix,Edge):pass
class SingleLoad(OnePrefix,Rejected):pass

class Whole(Shared):
    def __init__(self,loc,r):
        super().__init__(loc,r)
        self.shared.aux=None
        self.nvalid=0
    def frame_observer(self,m):
        if self.latest is None:
            return self.front.reuse_final(self.d,m,self.d['model'])
        return super().frame_observer(m)
    def follow(self):
        super().follow()
        if self.front.crosscheck:
            z=self.shared.last[-1]
            prev=self.earlier
            true_delta(z,self.observed_command,prev)
            self.nvalid+=1
    def frame(self,k):
        if self.front.crosscheck:
            self.earlier=self.d['monitor'].latest
            self.observed_command=self.d['last_command']
        return super().frame(k)
    def save(self):
        super().save()
        store('slew.json',dict(verified=self.nvalid,same_event=True))

def whole(cls=Whole,front=SingleFront,setup=None):
    if 'polynomial' in sys.argv:poly(cls,front,setup)
    else:run(cls,front,setup)
if __name__=='__main__':
    if 'exposure' in sys.argv:
        with private_servo(float(sys.argv[7])):whole(Whole,SingleLoad,prepare_edge)
    else:whole()
