"""TASK projection from the raw post-step state; dual transducer, one sensor clock."""
from overlap import *
import tier3
truthfn=backup.code.robot_interface_sensor_truth
Cuff=truthfn.__globals__['RobotInterfaceSensorTruth']
def present(p,side):
    # Same site velocity, orientation, load reference point and encoders.
    # The human observation also supplies the isolated evaluation-only fields.
    d=p.data
    rs=p._attachment_state(p.attachment_site_id)
    v=p._interface_value
    t=float(d.time)
    q=d.qpos[p.robot_qpos_indices].copy();dq=d.qvel[p.robot_dof_indices].copy()
    if side=='robot':
        x=-v.robot_wrench_world
        return Cuff(t,q,dq,rs.position_world_m,rs.rotation_world,rs.velocity_world_m_s,rs.angular_velocity_world_rad_s,
                    x[:3].copy(),x[3:].copy())
    x=v.human_wrench_world
    return Box(time_s=t,robot_q_rad=q,robot_dq_rad_s=dq,attachment_position_m=rs.position_world_m,
       attachment_rotation_matrix=rs.rotation_world,attachment_velocity_m_s=rs.velocity_world_m_s,
       attachment_angular_velocity_rad_s=rs.angular_velocity_world_rad_s,cuff_force_vector_n=x[:3].copy(),
       cuff_moment_vector_nm=x[3:].copy(),human_q_rad=d.qpos[p.human_qpos_indices].copy(),human_dq_rad_s=d.qvel[p.human_dof_indices].copy())
def same_projection(a,b):
    for key,x in vars(a).items():
        if not np.array_equal(x,getattr(b,key)):raise ValueError(('RAW_PROJECTION',key))
def binds(self):
    # Exact math and storage checks previously reached only by the shadow's model
    # instance. Rebind to the actual live objects, deliberately not their copies.
    d=self.d
    require(type(d['allocator']) is type(speed.alloc) and type(d['model']) is type(speed.mo),'MODEL_CLASS')
    speed.alloc=d['allocator'];speed.mo=tier3.mo=d['model']
class Lean(Overlap):
    def __init__(self,loc,r):
        super().__init__(loc,r)
        self.need_compare=getattr(r,'test',False)
        binds(self)
        self.sensor=backup.code.RobotCuffSensor(self.actual,self.d['measurement_layer'].case)
        self.cuff_backup=self.sensor.read_sensor
        self.sensor.read_sensor=self.cuff_read
        self.saved_observe=self.actual.observe
        self.original_update=self.d['observer'].update
        self.actual.observe=self.read
        self.d['observer'].update=self.update
        self.latest=None;self.comp=[0,0,0];self.stop_series=[]
        self.ready_at=self.w.steps
        self.orig_h=len(self.actual.interface_history)
    def take(self,side):
        require(not self.engine.active and self.w.steps==self.ready_at and
            self.w.steps in (self.start+self.trace_size,) and
            abs(self.w.steps*.00025-self.actual.data.time)<1e-10,'NATIVE_SAMPLE')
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
    def frame_observer(self,m):
        if self.latest is None:return super().frame_observer(m)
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
    def frame(self,k):
        f=super().frame(k)
        f.cuff=self.sensor.sample()
        return f
    def prepare_stop(self,f):
        a=self.loc['config']
        self.stop_terms=f.meas,f.cuff,f.t,a['cuff_force_limit_n'],a['cuff_moment_limit_nm']
        tau=self.bk.prepare(self.stop_terms,self.txn)
        self.stop_series.append((f.k,f.t,*f.cuff.cuff_force_vector_n,*f.cuff.cuff_moment_vector_nm,
                                 *f.meas.cuff_force_vector_n,*f.meas.cuff_moment_vector_nm,*tau))
        return tau
    def finish_motion(self):
        super().finish_motion()
        self.ready_at=self.w.steps
    def materialize(self):
        if self.published:return
        super().materialize()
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
    def save(self):
        super().save()
        np.save(out/'backup.npy',self.stop_series)
        store('project.json',dict(compare=self.need_compare,counts=self.comp,stats=dict(speed.stats),shared=lab.tick42.hits,
               final_interface_records=len(self.actual.interface_history),case=vars(self.sensor.case)))
def setup_lean(r):
    setup_parallel(r)
    r.test='check' in sys.argv
if __name__=='__main__':trial(int(sys.argv[1]),int(sys.argv[2]),cls=Lean,setup=setup_lean)
