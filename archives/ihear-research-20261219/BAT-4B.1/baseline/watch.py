"""One owned model per session. A synchronous guard, no additional process."""
import ctypes as C,subprocess,hashlib
from boot import *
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
