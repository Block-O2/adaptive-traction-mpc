"""One outstanding physical segment. No planning or feedback in the native lane."""
from watch import *
from admission import require
import copy
from scipy.spatial.transform import Rotation
class Constants(C.Structure):
    _fields_=[('parameter',D*28)]
class Span(C.Structure):
    _fields_=[('watch',A),('constants',A),('force',A),('rs',I),('hs',I),('count',I),('remaining',I),
              ('owner',I),('cmd',A),('last',A),('records',A),('times',A),('release',C.c_longlong),('done',I),('result',I)]
def generate():
    path=Path('../scratch/engineering_repair_r2_n3/runtime/side_backend/fast_native.cpp')
    src=path.read_text()
    sha=hashlib.sha256(path.read_bytes()).hexdigest()
    assert sha==json.loads(Path('../BAT-3C.9/data/build.json').read_bytes())['sha']
    def part(a,b):
        k=src.index(a);return src[k:src.index(b,k)]
    code='\n'.join([part('static double (* volatile scalar_power','struct Context'),
                    part('static void cross(','static PyObject* cross_vector('),
                    part('static void soft_limit_value','static PyObject* soft_limit_arrays'),
                    part('static void step_soft','static PyObject* plant_single_step'),
                    part('static bool rotation_interior','static PyObject* rotation_vector')])
    code+="""
static bool theta_inner(const double* R,double* theta) {
 if(!rotation_interior(R))return false;
"""+part(' double decisions[]={R[0]','return array(v,3);')+"""
 std::memcpy(theta,v,3*sizeof(double));return true;
}
static bool loads(Constants* c,mjModel* m,mjData* d,int rs,int hs,double* force_buf,double* row){
"""+src[src.index(' double state[36];int sites[]={rs,hs};',src.index('static PyObject* step_interface')):src.index(' auto row=evaluate(c,state,cb);')]
    code+=part(' auto rp=state;',' npy_intp dims[]={3,3};auto matrix=PyArray_SimpleNew(2,dims,NPY_DOUBLE);')
    code+=""" double theta[3];if(!theta_inner(B,theta))return false;
"""
    code+=part(' double force[3],couple[3],transport[3]',' auto result=PyTuple_New(10);')
    code+=part(' double scalars[]={.5*',' for(int i=0;i<4;i++){PyTuple_SET_ITEM')
    code+="""
 std::memcpy(row+31,human,sizeof(human));
 std::memcpy(row+37,x,sizeof(x));std::memcpy(row+40,u,sizeof(u));
 std::memcpy(row+43,theta,sizeof(theta));std::memcpy(row+46,omega,sizeof(omega));
 std::memcpy(row+49,robot,sizeof(robot));std::memcpy(row+55,scalars,sizeof(scalars));
"""
    code+=src[src.index(' for(int i=0;i<m->nv;i++)force[i]=0.;',src.index('static PyObject* step_interface')):src.index('return row;',src.index('static PyObject* step_interface'))].replace('force','force_buf').replace('qfrc_applied','qfrc_applied')
    code+='return true;\n}\n'
    return (out/'native_span.cpp').read_text().replace('// FUNCTIONS',code)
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
        require(not self.active and 0<=j<=len(self.rec)-count and 1<=count<=remain<=20 and self.key()==self.binding,'SPAN')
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
def test():
    lib=build_span()
    X=np.load('runs/short35/physical.npy',mmap_mode='r')
    a=lab.sensor_plant();b=lab.sensor_plant()
    rec=np.zeros((len(X),65));times=np.zeros((len(X),3),dtype=np.int64)
    engine=Engine(lib,initial(b),b,rec,times,True);report=[]
    try:
        for i in range(0,len(X)-5,53):
            # Independent kernel regression from measured boundary, actuator from
            # archived next step. Zero authority. A fresh original and candidate.
            x=X[i];u=np.array(X[i+1,7:13],copy=True)
            for p in (a,b):
                d=p.data;mujoco.mj_resetData(p.model,d)
                d.time=x[0];d.qpos[p.robot_qpos_indices]=x[13:19];d.qvel[p.robot_dof_indices]=x[19:25]
                d.qpos[p.human_qpos_indices]=x[25:27];d.qvel[p.human_dof_indices]=x[27:29]
                p.last_joint_torque=u.copy();d.ctrl[p.actuator_ids]=u;p._refresh()
            engine.begin(int(X[i+1,1]),u,1,1,i)
            a.step_native()
            y=engine.join()[-1];t=interface(y)
            ep=max(abs(b.data.qpos-a.data.qpos));ev=max(abs(b.data.qvel-a.data.qvel));ea=max(abs(b.data.qacc-a.data.qacc))
            ef=max(abs(t.human_wrench_world-a._interface_value.human_wrench_world))
            diffs={k:float(np.max(abs(np.subtract(getattr(t,k),getattr(a._interface_value,k))))) for k in t.__dataclass_fields__}
            report.append(dict(i=i,q=ep,v=ev,a=ea,force=ef,us=(times[i,2]-times[i,1])/1000,**diffs))
            if len(report)==1:print('first',report[-1])
        print('max', {k:max(r[k] for r in report) for k in report[0]},'tot',len(report))
        assert all(all(x==0 for k,x in r.items() if k not in ('i','us')) for r in report)
    finally:
        engine.close()
        table('regression.csv',report)
if __name__=='__main__':test()
