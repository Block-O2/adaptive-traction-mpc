"""Same sole reversible writer, joined to the last concurrent parent step.
The caller is the only issuer. The physics thread or (if already idle)
the joining caller executes exactly one load on the same mjData. Only the
original interlock can expose it to integration.
"""
from one_sample import *
import ctypes as C
F=('last_joint_torque','last_unclipped_joint_torque','last_force','last_moment')
class Port(C.Structure):
    _fields_=[('live',C.c_void_p*4),('input',C.c_double*18),('output',C.c_double*18),('ctrl',C.c_double*6),
              *[(i,C.c_longlong) for i in ('deadline','ready','begin','available','restored')],
              *[(i,C.c_int) for i in ('previous','strict','rc','actor','close_parent','applied_tail')]]
def setup(p,r):
    assert p.model.nu==6 and sorted(p.actuator_ids)==list(range(6)) and not hasattr(r,'tx')
    r.tx=Port()
    j=r.lib.join_with_port;j.argtypes=[C.c_void_p]*3;j.restype=C.c_int
    assert r.lib.sizeof_port()==C.sizeof(Port)
    r.oracle='oracle' in sys.argv
    r.verify_actuator=type(p).apply_executable_command
    r.writer_verified=0
    r.cbids=tuple(p.actuator_ids)
    (out/'port_writer.txt').write_text(inspect.getsource(r.verify_actuator))
def offer(obj,w,c,e,D):
    r=obj.resources;b=obj.engine;p=b.plant;t=r.tx
    old=w.applied_commands[-1]
    require(c.feasible and b.active and b.block.count==19 and b.block.remaining==20 and
        w.active_receipt_index==b.block.owner==len(w.applied_commands)-1 and
        old['applied'] and old['native_steps']==0 and w.active and not w.limit_violations
        and getattr(b,'load',None) is None and not w.runtime.get('stage1g_owner_revoked') and
        obj.buffer is None and tuple(p.actuator_ids)==r.cbids==tuple(b.watch.ctrl),'PORT_OWNER')
    # The four Python array objects are stable and physically idle until C runs.
    # No read of d.ctrl or any other mjData field during asynchronous advancement.
    arrays=tuple(getattr(p,k) for k in F)
    for i,(a,n) in enumerate(zip(arrays,(6,6,3,3))):
        require(type(a) is np.ndarray and a.dtype==np.float64 and a.shape==(n,) and a.flags.c_contiguous
                  and a.flags.writeable and a.flags.aligned,'ACTUATOR_ARRAY')
        t.live[i]=a.ctypes.data
    fp=signature(c)
    C.memmove(C.addressof(t)+Port.input.offset,b''.join(fp),144)
    t.close_parent=int(getattr(obj,'native_tail',False));t.applied_tail=0
    t.previous=w.active_receipt_index;t.deadline=D;t.strict=int(obj.strict);t.rc=-1
    t.ready=t.begin=t.available=t.restored=0
    obj.proposed=fp,arrays
    e.update(stage_step=w.steps+19,offered_ns=now())
    b.load=t

def take(obj,w,c,e,D,origin,epoch,reject):
    r=obj.resources;p=obj.engine.plant;t=r.tx
    require(not obj.engine.active and obj.engine.load is None and e['stage_step']+t.applied_tail==w.steps and
           w.active_receipt_index==t.previous and obj.buffer is None,'PORT_OVERLAP')
    fp,objects=obj.proposed
    obj.proposed=None
    e.update(closed_parent=t.applied_tail,native_port=t.actor,writer_ns=t.begin,port_rc=t.rc)
    before=int(obj.engine.times[obj.engine.idx+18,2])
    if t.rc==4:
        require(obj.strict and t.begin>D and not t.available,'PORT_REFUSAL')
        reject('NO_NATIVE_WRITE_WINDOW')
    require(t.rc==0 and t.restored>=t.available>=t.begin>=t.ready>=max(e['offered_ns'],before)
           and all(a is getattr(p,n) for n,a in zip(F,objects)) and fp==signature(c),'PORT_RESTORE_OR_MUTATION')
    A=t.available
    e.update(restore_ns=t.restored,available_ns=A,returned_image_ns=now())
    if D:
        i,q=ceil_grid(epoch,A,e['stage_step']-origin);i+=origin
        e.update(availability_step=i,target=i,quantization_ns=q)
        if i!=e['stage_step']+1 or not 0<=q<=H:reject('QUANTIZATION_OR_COVERAGE')
    require(t.close_parent==t.applied_tail,'PARENT_TAIL_MISSING')
    # Image is reconstructed from read-back, not from candidate intent.
    bits=bytes(t.output)
    require(bits==b''.join(fp),'PORT_FIELDS')
    a=np.frombuffer(bits,dtype='<f8')
    fields=dict(zip(F,(a[:6],a[6:12],a[12:15],a[15:])))
    img=np.frombuffer(bytes(t.ctrl),dtype='<f8'),fields
    require(np.array_equal(img[0][p.actuator_ids],c.joint_torque_command_nm),'PORT_CTRL')
    if r.oracle:
        probe=Box(data=Box(ctrl=p.data.ctrl.copy()),actuator_ids=p.actuator_ids)
        r.verify_actuator(probe,c)
        y,z=snapshot(probe)
        require(y.tobytes()==img[0].tobytes() and all(z[n].tobytes()==fields[n].tobytes() for n in F)
             and np.array_equal(p.data.ctrl[p.actuator_ids],w.applied_commands[-1]['command_torque_nm']),'WRITER_ORACLE')
        r.writer_verified+=1
    return img,fp
class WithPort:
    def boot(self,w,d):
        super().boot(w,d)
        setup(self.p,self.resources)
    def offer(self,w,c,source):
        e=self.e
        require(not self.unconfirmed and e['source_ns']==w.source_ns(source),'NOT_KNOWN')
        req=w.runtime.get('plan_to_activate')
        if req and self.pace and e['deadline']-req.sensor_capture_ns>=100000000:self.reject('PLAN_AGE_EXPIRED')
        offer(self,w,c,e,e['deadline'] if self.pace else 0)
    def stage(self,c,e,i,D,w):
        if not e.get('offered_ns'):
            # The original synchronous entry (no worker dispatch) is independent.
            return super().stage(c,e,i,D,w)
        e['prewrite_ns']=self.resources.tx.ready
        img,fp=take(self,w,c,e,D if self.pace else 0,0,self.E,self.reject)
        self.buffer=c,fp,img
    def save(self):
        super().save()
        r=self.resources
        if hasattr(r,'tx'):
            store('port.json',dict(control=1,frames=self.w.steps,oracle=r.oracle,verified=r.writer_verified))
class PortFront(WithPort,SingleFront):pass
class PortLoad(WithPort,SingleLoad):pass

class Native(Whole):
    def arrival(self,c,*,source_sample_time_s):
        e=self.event;w=self.w
        require(self.reserve_steps==1 and self.m==20 and self.once is not c and self.slot.item
            and self.slot.last<w.active_receipt_index and not self.slot.unknown and not self.slot.revoked
            and self.bk.pending is not None and source_sample_time_s==self.f.t,'PRELOAD')
        self.eligibility(self.plan)
        self.slot.item.check(w.active_receipt_index,e['effect'],c,self.ref,self.phase)
        if self.paced and self.due-(self.actual_req or self.epoch)>=100000000:self.issue('PLAN_EXPIRED_AT_GRID')
        self.once=c
        offer(self,w,c,e,self.due if self.paced else 0)
        return super().arrival(c,source_sample_time_s=source_sample_time_s)
    def preload(self,c):
        e=self.event;w=self.w
        prior=completed_predecessor(w) if self.resources.tx.applied_tail else verify_active(w)
        require(prior['native_steps']==19+self.resources.tx.applied_tail
                and w.steps==e['effect']-1+self.resources.tx.applied_tail and
                self.once is c and self.bk.pending is not None and self.slot.item and not self.slot.revoked,'PORT_SLOT')
        e['arm_ns']=self.resources.tx.ready
        self.buffer,_=take(self,w,c,e,self.due if self.paced else 0,self.origin,self.epoch,self.issue)
        e['source_to_available']=e['available_ns']-e['source_ns']
if __name__=='__main__':
    if 'exposure' in sys.argv:
        with private_servo(float(sys.argv[7])):whole(Native,PortLoad,prepare_edge)
    else:whole(Native,PortFront)
