"""One full-period pipeline with a single live TASK observation at each boundary.

Read after the 20th integration of the PARENT, apply the unchanged instantaneous
approval, complete the prepared transaction and only then start new steps.
The same observation is used at the next call. It records the predecessor,
never the yet-to-be-accepted next actuator. No second sensor lookup.
"""
from transition import *

def compare_at(idx,x,y):
    def same(v,z,path):
        if type(v)!=type(z):return False
        if isinstance(v,np.ndarray):
            return v.shape==z.shape and v.dtype==z.dtype and np.array_equal(v,z,equal_nan=True)
        if isinstance(v,(float,np.floating)):
            return v==z or np.isnan(v) and np.isnan(z)
        if v is None or type(v) in (str,int,bool,bytes) or isinstance(v,enum.Enum):return v==z
        if isinstance(v,dict):return list(v)==list(z) and all(same(v[k],z[k],path+'.'+k) for k in v)
        if isinstance(v,(tuple,list)):return len(v)==len(z) and all(same(a,b,path) for a,b in zip(v,z))
        if hasattr(v,'__dict__'):return same(vars(v),vars(z),path)
        return v==z
    for i,(a,b) in enumerate(zip(x,y)):
        if i==3:
            # Command slew history is not a motion estimate. Compare all values
            # participating in prewrite safety and retain the separate slew audit.
            for k in vars(a):
                if 'command' in k or 'torque' in k:continue
                require(same(getattr(a,k),getattr(b,k),k),'EDGE_ESTIMATE_'+str((idx,k)))
        else:
            for k in vars(a):
                require(same(getattr(a,k),getattr(b,k),k),'EDGE_DIFFERENCE_'+str((idx,i,k)))

class JointSensor:
    def __init__(self,main):
        self.main=main
        self.monitor=main.d['monitor']
        self.aux=main.w.veto if 'double' in sys.argv else None
        self.n=0;self.compared=0;self.slew=[]
    def read(self,w):
        t=self.main;d=t.d
        e=t.event
        parent=w.active_receipt_index
        require(t.m==20 and not t.engine.active and t.w is w and w.steps==t.txn.step+20
             and w.applied_commands[parent]['native_steps']==20 and parent==e['parent']==t.txn.parent
             and t.trace_size==w.steps-t.start and w.steps==t.ready_at and t.buffer is not None
             and t.slot.item is not None and not t.slot.unknown and w.active and not w.limit_violations,'SENSOR_EDGE')
        if self.aux:self.aux.read(w)
        # Uses the same w.capture and the same estimator as every other real observation.
        # The monitor sees the torque that actually covered [s,s+20).
        w.capture()
        m,g,o,it=t.latest
        z=self.monitor.latest
        require(m.new_sample and m is d['measurement_layer'].current and g is d['model'] and
            o.sample_timestamp_s==z.sample_timestamp_s==m.sample_time_s==w.plant.data.time and
            z.fast_motion_valid and o.human_model_version=='351' and t.solved_at!=w.steps and
            np.array_equal(d['last_command'].joint_torque_command_nm,w.plant.last_joint_torque),'SENSOR_STREAM')
        self.last=replace(o,human_model_version='belief_351'),it,m,z
        t.solved_at=w.steps
        e.update(sampled_ns=w.samples[-1]['source_capture_ns'],sampled_parent=parent)
        self.n+=1
        if self.aux:
            compare_at(self.n,self.last,self.aux.last)
            self.compared+=1
            self.slew.append(dict(k=t.f.k,fields=[k for k in vars(z) if 'command' in k or 'torque' in k]))
        return self.last

class Shared(Steady):
    def __init__(self,loc,r):
        super().__init__(loc,r)
        require(self.m==20 and self.w.steps==self.start,'SINGLE_BOUNDARY_REQUIRED')
        self.w.veto=self.shared=JointSensor(self)
        self.solved_at=-1
    def follow(self):
        e=self.event;w=self.w
        require(self.slot.unknown and self.solved_at==w.steps==e['effect'] and
                w.samples[-1]['source_capture_ns']==e['sampled_ns'] and
                w.active_receipt_index==e['sampled_parent']+1,'NO_CURRENT_RECEIPT')
        self.confirm_after_history()
        e['native_end_ns']=e['parent_end_ns']
    def save(self):
        super().save()
        store('joint_observation.json',dict(same_mjdata=True,compared=self.shared.compared,
              live=self.shared.n,monitor='previous actual command',delta=20,aux_rows=self.shared.slew))
if __name__=='__main__':test(cls=Shared)
