from __future__ import annotations
from common import Box, C, H, Path, Rotation, ceil_grid, hashlib, inspect, lab, mujoco, now, np, os, out, require, rt, store, subprocess, sys

from admission import signature,snapshot
I=C.c_int;D=C.c_double;A=C.c_void_p
class Watch(C.Structure):
    _fields_=[('m',A),('d',A),('g',I*5),('ctrl',I*6),('rq',I*6),('rv',I*6),('hq',I*2),('hv',I*2),
              ('joints',I*6),('bed',I),('weld',I),('rvel',D*6),('torque',D*6),('qmin',D*2),
              ('qmax',D*2),('speed',D*2),('accel',D*2),('force',D),('moment',D)]
def build_watch():
    p=Path(mujoco.__file__).resolve().parent
    dest=out/'guard.so'
    cfg=['g++','-std=c++17','-O3','-fPIC','-shared','-fno-fast-math','-ffp-contract=off','-I'+str(p/'include'),
          str(out/'native_watch.cpp'),str(next(p.glob('libmujoco.so.*'))),'-Wl,-rpath,'+str(p),'-o',str(dest)]
    subprocess.run(cfg,check=True)
    lib=C.PyDLL(str(dest))
    assert lib.check_layout(C.sizeof(Watch))==1
    chk=lib.monitor_once
    chk.argtypes=[C.POINTER(Watch),A,D,A,A,A];chk.restype=I
    store('compile.json',dict(cmd=cfg,source_hash=hashlib.sha256((out/'native_watch.cpp').read_bytes()).hexdigest(),
        version=subprocess.check_output(['g++','--version']).decode()))
    return chk
def address(v):
    if type(v) is not np.ndarray or v.dtype!=np.float64 or v.shape!=(6,) or not v.flags.c_contiguous:
        raise RuntimeError('WATCH_STORAGE')
    return v.ctypes.data
class NativeWatch:
    def __init__(self,g,fun,count,compare=False):
        p=g.plant;s=g.spec
        self.g=g;self.fun=fun;self.compare=compare
        self.slow=0;self.n=0
        args=[g.ids,p.actuator_ids,p.robot_qpos_indices,p.robot_dof_indices,p.human_qpos_indices,p.human_dof_indices,p.robot_joint_ids]
        sizes=[p.model.ngeom,p.model.nu,p.model.nq,p.model.nv,p.model.nq,p.model.nv,p.model.njnt]
        assert all(len(k)==t._length_ and min(k)>=0 and max(k)<lim for k,(_,t),lim in zip(args,Watch._fields_[2:9],sizes))
        assert 0<=p.bed_geom_id<p.model.ngeom and 0<=p.weld_id<p.model.neq
        assert p.data.qpos.dtype==np.float64
        self.data=Watch(p.model._address,p.data._address,*[tuple(k) for k in args],p.bed_geom_id,p.weld_id,
                   tuple(rt.CR12_VELOCITY_LIMITS_RAD_S),tuple(p.torque_limits_nm),tuple(p.human.q_min_rad),tuple(p.human.q_max_rad),
                   tuple(s.task_joint_velocity_limit_rad_s),tuple(s.task_joint_acceleration_limit_rad_s2),
                   g.config['cuff_force_limit_n'],g.config['cuff_moment_limit_nm'])
        self.ptr=C.pointer(self.data);self.orig=g.physical
        self.rows=np.empty((count,37))
        self.addr=self.rows.ctypes.data
        self.pos=self.rows.strides[0];self.plant=p
        self.trial=0
    def check(self):
        p=self.plant;w=self.g.wall;index=w.active_receipt_index
        if self.n>=len(self.rows) or self.data.m!=p.model._address or self.data.d!=p.data._address:raise RuntimeError('NATIVE_MODEL')
        r=w.applied_commands[index]
        code=self.fun(self.ptr,self.addr+self.pos*self.n,index,address(p._interface_value.human_wrench_world),
              address(r['command_torque_nm']),address(p.last_joint_torque))
        if code<0:self.g.fail('NATIVE_INPUT')
        if code:
            self.slow+=1;self.orig()
        elif self.compare:
            self.orig()
            if not np.array_equal(self.rows[self.n],self.g.native[-1]):raise RuntimeError('NATIVE_REFERENCE_MISMATCH')
            self.trial+=1
        else:self.g.native.append(self.rows[self.n])
        self.n+=1
class Constants(C.Structure):
    _fields_=[('parameter',D*28)]
class Span(C.Structure):
    _fields_=[('watch',A),('constants',A),('force',A),('rs',I),('hs',I),('count',I),('remaining',I),
              ('owner',I),('cmd',A),('last',A),('records',A),('times',A),('release',C.c_longlong),('done',I),('result',I)]

def generate():
    code=(out/'lane.cpp').read_text()
    if 'mirror' in sys.argv:
        code=code.replace('// Optional in the private frozen simulation.', '#define CHECK_REUSE\n// Optional in the private frozen simulation.')
    store('wake_policy.json',dict(width=1,closing_steps=1,spare=[],added_wait_bound_us=0))
    return code
def build_span():
    code=generate()
    (out/'compiled_span.cpp').write_text(code)
    p=Path(mujoco.__file__).resolve().parent
    dest=out/'span.so'
    libs={x.split()[-1] for x in Path('/proc/self/maps').read_text().splitlines() if 'numpy.libs/libscipy_openblas64_' in x}
    assert len(libs)==1
    cfg=['g++','-std=c++17','-O3','-fPIC','-pthread','-shared','-fno-fast-math','-ffp-contract=off','-fno-builtin-pow','-I'+str(p/'include'),
          str(out/'compiled_span.cpp'),str(next(p.glob('libmujoco.so.*'))),*libs,'-Wl,-rpath,'+str(p),'-o',str(dest)]
    subprocess.run(cfg,check=True)
    lib=C.CDLL(str(dest))
    assert lib.check_layout(C.sizeof(Watch))==lib.sizes(C.sizeof(Span),C.sizeof(Constants))==1
    for name,args,rt0 in [('execute_span',[A],None),('open_span',[I],A),('one_span',[A,A],I),
                   ('join_span',[A],None),('close_span',[A],None)]:
        fn=getattr(lib,name);fn.argtypes=args;fn.restype=rt0
    store('compile_span.json',dict(command=cfg,sha=hashlib.sha256(code.encode()).hexdigest(),
            compiler=subprocess.check_output(['g++','--version']).decode()))
    return lib
class Engine:
    def __init__(self,lib,watch,plant,records,times,concurrent=False):
        self.lib=lib;self.plant=p=plant;self.rec=records;self.times=times;self.active=False
        self.closed=False
        self.watch=watch
        self.native_fn=inspect.getclosurevars(p.step_native).nonlocals
        self.binding=self.key()
        u=p.interface_parameters
        fields=np.r_[u.translation_stiffness_n_m,u.translation_damping_ns_m,u.rest_translation_human_m,
             Rotation.from_rotvec(u.rest_rotation_rotvec_human_rad).as_matrix().ravel(),u.rotation_stiffness_nm_rad,
             u.rotation_damping_nms_rad,self.native_fn['soft_key'](p.human)]
        assert len(fields)==28 and np.isfinite(fields).all()
        self.c=Constants(tuple(fields))
        assert records.dtype==np.float64 and times.dtype==np.int64 and records.flags.c_contiguous and times.flags.c_contiguous
        assert records.shape==(len(times),65) and times.shape[1]==3 and p.interface_generalized_force.shape==(8,)
        assert p.interface_generalized_force.dtype==np.float64 and p.interface_generalized_force.flags.c_contiguous
        assert 0<=p.attachment_site_id<p.model.nsite and 0<=p.sleeve_site_id<p.model.nsite
        self.block=Span(C.addressof(watch),C.addressof(self.c),p.interface_generalized_force.ctypes.data,
                        p.attachment_site_id,p.sleeve_site_id)
        self.ptr=C.pointer(self.block)
        self.lane=lib.open_span(int(os.environ['PHYS_CPU'])) if concurrent else None
        if concurrent:require(self.lane,'PHYSICAL_EXECUTOR')
    def key(self):
        p=self.plant;g=self.native_fn
        return (p.model._address,p.data._address,g['parameter_key'](p.interface_parameters),
                g['soft_key'](p.human),p.attachment_site_id,p.sleeve_site_id,p.weld_id,
                tuple(p.human_qpos_indices),tuple(p.human_dof_indices),id(p.interface_generalized_force))
    def begin(self,recid,cmd,count,remain,j,release=0):
        require(not self.closed and not self.active and 0<=j<=len(self.rec)-count and 1<=count<=remain<=20 and self.key()==self.binding,'SPAN')
        b=self.block
        self.hold=cmd,self.plant.last_joint_torque
        b.owner=recid;b.cmd=address(cmd);b.last=address(self.hold[1]);b.count=count;b.remaining=remain
        b.records=self.rec.ctypes.data+self.rec.strides[0]*j
        b.times=self.times.ctypes.data+self.times.strides[0]*j
        b.release=release
        self.active=True;self.idx=j
        if self.lane:require(self.lib.one_span(self.lane,self.ptr),'BUSY')
        else:self.lib.execute_span(self.ptr)
    def join(self):
        require(self.active,'NO_ACTIVE_SPAN')
        request=getattr(self,'load',None)
        if request is not None:
            require(self.lane and self.lib.join_with_port(self.lane,self.ptr,C.byref(request))==1,'PORT_COLLISION')
            self.load=None
        elif self.lane:self.lib.join_span(self.lane)
        self.active=False
        b=self.block
        if b.result or b.done!=b.count:raise RuntimeError(('INTEGRATION',b.done,b.count,b.result))
        require(self.key()==self.binding,'BINDING_CHANGED')
        return self.rec[self.idx:self.idx+b.done]
    def close(self):
        if self.lane:
            self.lib.join_span(self.lane)
            self.lib.close_span(self.lane);self.lane=None
        self.closed=True
def interface(x):
    from traction_mpc_stage3.spring_damper_interface import InterfaceState as I
    return I(x[37:40],x[40:43],x[43:46],x[46:49],x[31:37],x[49:55],*x[55:59])
def initial(plant):
    p=plant;m=p.model;ids=[m.geom(k).id for k in lab.pred.ScientificGuard.parts]
    return Watch(m._address,p.data._address,tuple(ids),tuple(p.actuator_ids),tuple(p.robot_qpos_indices),
             tuple(p.robot_dof_indices),tuple(p.human_qpos_indices),tuple(p.human_dof_indices),tuple(p.robot_joint_ids),
             p.bed_geom_id,p.weld_id,tuple(rt.CR12_VELOCITY_LIMITS_RAD_S),tuple(p.torque_limits_nm),tuple(p.human.q_min_rad),
             tuple(p.human.q_max_rad),tuple(lab.spec.task_joint_velocity_limit_rad_s),tuple(lab.spec.task_joint_acceleration_limit_rad_s2),
             lab.pred.I['force'],lab.pred.I['moment'])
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
