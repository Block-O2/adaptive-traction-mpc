from __future__ import annotations
from common import Box, P, contextmanager, cr, dataclasses, guard6, hashlib, inspect, json, lab, lp, math, mujoco, np, orig, out, patch, pickle, require, rigid, rt, service6, speed, sys, textwrap, tier3, tier4, types, upper
from admission import Delayed
from native_lane import NativeWatch, build_span

import prepared as pr
from prepared import compatible, original_tool
entry=upper.entry
jet=lab.jet
Bag=Box
def rebind(f,**kw):
    return types.FunctionType(f.__code__,dict(f.__globals__,**kw),f.__name__,f.__defaults__)
import kernels as frozen
from kernels import mount

def entry_split():
    station=upper.stationary
    ic=station.__globals__['inspect_candidate']
    n=ic.__globals__
    xx=station.__globals__
    pre=mount(frozen.reference,xx)
    geometry=mount(frozen.geometry,n)
    pt=Bag(q_rad=upper.start.copy(),dq_rad_s=np.zeros(2),ddq_rad_s2=np.zeros(2))
    s=pre(pt,upper.OUT);tag=s.digest
    sch,lim,ph=upper.sch,upper.lim,upper.outph
    evaluator,bounds,evidence=geometry(s,sch,lim,ph.sign)
    k=service6.model_key(upper.belief,evaluator)
    limits=pickle.dumps((lim,ph.sign),5)
    def obtain(x,phase):
        if phase is not upper.OUT or not np.array_equal(jet(pt),jet(x)):raise ValueError('ENTRY_REF')
        return s
    def certify(path,scheduler,belief,ls,sign):
        if (path is not s or s.digest!=tag or scheduler is not sch or evaluator is not sch.clearance_evaluator or
            k!=service6.model_key(belief,evaluator) or k!=lab.key or limits!=pickle.dumps((ls,sign),5)):
            raise ValueError('ENTRY_BIND')
        return evaluator,bounds.copy(),evidence.copy()
    inspection=mount(frozen.inspect_candidate,n,certify=certify)
    st=mount(frozen.stationary,xx,obtain=obtain,inspect_candidate=inspection)
    return rebind(entry,stationary=st)
from sensors import robot_interface_sensor_truth as truthfn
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
def setup_lean(r):
    setup_parallel(r)
    r.test='check' in sys.argv
def setup_grid(r):
    setup_lean(r)
    r.mode=sys.argv[5]
    require(r.mode in ('science','enforce','diagnostic'),'MODE')
def config(r):
    r.lead=int(sys.argv[3])
    r.first=int(sys.argv[4])
def setup_parallel(r):
    config(r)
    r.lib=build_span()
def shape(t):
    return (type(t),t.translation.dtype.str,t.rotation.dtype.str,t.translation.shape,t.rotation.shape,
           t.translation.tobytes(),t.rotation.tobytes())

def correction():
    return mount(frozen.clearance_acceleration_correction,tier3.orig_correction.__globals__,difference=difference)

def difference(model,q,dq,b,a):
    u=model.inverse_dynamics(q,dq,b)
    return u-(u if b.dtype==a.dtype and b.shape==a.shape and b.tobytes()==a.tobytes() else model.inverse_dynamics(q,dq,a))

def guard_core():
    return mount(frozen.write,P.ScientificGuard.write.__globals__)

def configure_reuse(r):
    r.check_guard=guard_core()
    r.correction=correction()
def prepare_station(r):
    S=r.initial.__globals__['stationary']
    f=S.__globals__;fun=f['components']
    assert fun is lp.components
    x=Box(q_rad=upper.start.copy(),dq_rad_s=np.zeros(2),ddq_rad_s2=np.zeros(2))
    hard=upper.lim.acceleration;direction=upper.outph.sign
    span0=abs(upper.go-lab.spec.start_return_target_rad)
    z0=np.zeros((1,2))
    jerk=z0*direction*hard/lp.H
    pts=lp.jets(x,jerk,lp.GAUSS_U*lp.H)
    raw=lp.wrench_batch(upper.mo,*(a.reshape(-1,2) for a in pts))
    shape0=raw.shape
    root=pickle.dumps(upper.mo,5)
    def proof(x,sign,hard,span):
        return lab.jet(x).tobytes(),np.asarray(sign).tobytes(),np.asarray(hard).tobytes(),span.tobytes()
    fixed=proof(x,direction,hard,span0)
    bits=raw.tobytes()
    a=fun(z0,x=x,sign=direction,hard_accel=hard,span=span0,model=upper.mo,residual=np.zeros(6),arm='C3')
    ra,rj,rp=[y.copy() for y in a[2:5]]
    for y in (ra,rj,rp):y.flags.writeable=False
    def parts(z,*,x,sign,hard_accel,span,model,residual,arm):
        require(fixed==proof(x,sign,hard_accel,span)
            and arm=='C3' and model is upper.mo and (r.entry_model_ok(model) if hasattr(r,'entry_model_ok') else pickle.dumps(model,5)==root) and
            z.shape==(1,2) and z.dtype==np.float64 and not np.any(z),'ENTRY_SIGNATURE')
        wrench=(np.frombuffer(bits,dtype=np.float64).reshape(shape0)+residual).reshape(-1,5,6)
        force_mean=np.linalg.norm(wrench[:,:,:3],axis=2)@lp.GAUSS_W
        res=.01*ra+.02*rj-.15*rp+force_mean/200,force_mean,ra,rj,rp,wrench
        if r.oracle:
            o=fun(z,x=x,sign=sign,hard_accel=hard_accel,span=span,model=model,residual=residual,arm=arm)
            require(all(a.shape==b.shape and a.tobytes()==b.tobytes() for a,b in zip(res,o)),'ENTRY_WRENCH_DELTA')
        r.wrench_checks+=1
        return res
    f['components']=parts
    r.wrench_checks=0;r.native_entry=True
    r.compare='oracle' in sys.argv
def fn_with_globals(fn,**kw):
    g=types.FunctionType(fn.__code__,dict(fn.__globals__,**kw),fn.__name__,fn.__defaults__,fn.__closure__)
    g.__kwdefaults__=fn.__kwdefaults__
    return g

def identity_setup(r):
    prepare_station(r)
    # Reference-only objects retained in the already isolated preparation.
    a=r.initial.__globals__['stationary'].__globals__
    inspect_plan=a['inspect_candidate'];cert=inspect_plan.__globals__['certify']
    ev=inspect.getclosurevars(cert).nonlocals['evaluator'];b=upper.belief
    roots=pr.seal(b,ev);key=lab.model_key(b,ev)
    geom=pr.seal(upper.mo)
    def ident(x,c):
        require(x is b and c is ev and guard6.same(roots) and key==lab.key,'ENTRY_KEY_CHANGED')
        if r.oracle:require(key==lab.model_key(x,c),'KEY_MISMATCH')
        r.key_reads+=1
        return key
    def modelvalid(obj):
        require(obj is upper.mo and guard6.same(geom),'M0_CHANGED')
        return True
    r.key_reads=0
    inspect_plan.__globals__.update(certify=fn_with_globals(cert,service6=Box(model_key=ident)),model_key=ident)
    r.entry_model_ok=modelvalid
    r.first_pred=Delayed(r.m)
    r.derive_key=ident
def guard_factory(r):
    def create(loc,slot):
        g=r.layout;p=g.plant;d=loc['runtime'];w=g.wall
        spec=g.spec
        require(w is d['wall_session'] and p is w.plant is d['plant'] and spec is loc['spec']
            and w.scientific and w.sensor_steps==20 and w.dt==.00025 and guard6.same(r.frozen_prep)
            and r.guard_load_limits==(loc['config']['cuff_force_limit_n'],loc['config']['cuff_moment_limit_nm'])
            and g.env is loc['clearance'].envelope and not hasattr(g,'tx')
            and g.ids==[p.model.geom(n).id for n in g.parts] and np.array_equal(g.size,p.model.geom_size[g.ids,:2])
            and np.array_equal(g.capsules,p.model.geom_type[g.ids]==mujoco.mjtGeom.mjGEOM_CAPSULE),'TASK_GUARD_LAYOUT')
        # Names, topology, geometric and numeric fingerprints are live.
        g.runtime=d;g.config=loc['config'];g.first_receipt=w.active_receipt_index;g.initial_step=w.steps
        g.tx=slot;g.fast=[];g.native=[];g.failure=None
        g.writer=p.apply_executable_command
        g.step=w._step
        p.apply_executable_command=g.write;w._step=g.checked_step
        d['supervisor']._enter_brake=lambda track_reference,trigger:g.fail(trigger)
        d['supervisor']._brake=lambda **k:g.fail('SUPERVISOR_BRAKE')
        return g
    return create

def monitor_factory(r):
    def create(g,fun,n,compare):
        v=r.pre_watch
        require(g is v.g and fun is v.fun and n>0 and v.n==0 and
                bytes(v.data)==bytes(r.front.engine.watch),'TASK_NATIVE_GUARD')
        # Only this first call can use the reference guard; all subsequent
        # native checks occur in execute_span under the same constants.
        if r.oracle:
            match=NativeWatch(g,fun,n,False)
            require(bytes(v.data)==bytes(match.data),'FIRST_WATCH_MISMATCH')
        v.compare=compare
        return v
    return create
class Pair:
    def __init__(self,audit):self.count=0;self.audit=audit
    def __getitem__(self,z):
        if (type(z) is tuple and len(z)==2 and type(z[0]) is np.ndarray and type(z[1]) is np.ndarray and
            z[0].ndim==z[1].ndim==1 and z[0].dtype==z[1].dtype==np.float64):
            self.count+=1
            res=np.concatenate(z)
            if self.audit:require(compatible(res,np.r_[z]),'PAIR')
            return res
        return np.r_[z]

class SmallArrays:
    def __init__(self,audit=False):
        self.__dict__.update(vars(np))
        self.r_=Pair(audit);self.audit=audit;self.hits=0
        self.cross=P.accel.cross;self.allclose=self.match
    def match(self,x,y,*a,**kw):
        # All other tolerances, masks, infinities, NaNs, shapes and
        # nonmatching commands stay with the registered NumPy predicate.
        if (not a and kw=={'rtol':0,'atol':1.e-10} and type(x) is np.ndarray and type(y) is np.ndarray
            and x.dtype==y.dtype==np.float64 and x.shape==y.shape==(6,)
            and x.tobytes()==y.tobytes() and np.isfinite(x).all()):
            self.hits+=1
            if self.audit:require(np.allclose(x,y,*a,**kw),'TORQUE_DECISION')
            return True
        return np.allclose(x,y,*a,**kw)

def data_copy(m):
    # Same flat measurement. Fall back for any added, nested or optional fields.
    if dataclasses.is_dataclass(m):
        row={}
        for name,value in vars(m).items():
            if type(value) is np.ndarray and not value.dtype.hasobject:
                row[name]=value.copy(order='K')
            elif type(value) in (float,int,str,bool,type(None)):row[name]=value
            else:return dataclasses.asdict(m)
        if row.keys()==m.__dataclass_fields__.keys():return row
    return dataclasses.asdict(m)
def prepare_tight(r):
    identity_setup(r)
    r.ops=SmallArrays('oracle' in sys.argv)
    r.arm.__wrapped__.__globals__['np']=r.ops
    r.check_guard.__globals__['np']=r.ops
    r.boundary_calls=0;r.verified=0
    # Private delegates for the _current_ boundary. No earlier measurement is reused.
    def convert(m):
        result=data_copy(m)
        if r.ops.audit:
            require(compatible(result,dataclasses.asdict(m)),'BOUNDARY_COPY')
            r.verified+=1
        r.boundary_calls+=1
        return result
    r.fresh=fn_with_globals(rt._capture_boundary,np=r.ops,asdict=convert)
@contextmanager
def symmetric_limit():
    typ=tier4.robot
    original=typ.torque_limits_nm
    hits=[0]
    def get(self):
        a=self.model.actuator_ctrlrange[self.actuator_ids]
        if a.shape==(6,2) and a.dtype==np.float64 and (a[:,0]==-a[:,1]).all() and np.isfinite(a).all():
            ret=a[:,1].copy()
            if 'oracle' in sys.argv:require(compatible(ret,original.fget(self)),'LIMITS')
            hits[0]+=1
            return ret
        return original.fget(self)
    with patch.object(typ,'torque_limits_nm',property(get)):yield hits
def robot_bytes(r):
    m=r.model
    v=np.empty(mujoco.mj_sizeModel(m),dtype=np.uint8)
    mujoco.mj_saveModel(m,None,v)
    ids=(r.joint_ids,r.qpos_indices,r.dof_indices,r.actuator_ids)
    return (hashlib.sha256(v).hexdigest(),r.attachment_site_id,r.attachment_body_id,*(a.tobytes() for a in ids))

def share_robot(r):
    prepare_tight(r)
    # Copy only the leaf function in the already scoped loaded-context cache.
    act=r.arm.__wrapped__.__globals__
    wrap=act['build_stage5_loaded_execution_context']
    require(wrap.__module__=='tick42' and 'original' in wrap.__code__.co_freevars,'WRAPPER_CHANGED')
    old=inspect.getclosurevars(wrap).nonlocals['original']
    cv=cr.SensorBoundaryStage4Plant.robot_joint_control_velocity_snapshot
    selector=cr.SensorBoundaryStage4Plant.control_feedback_velocity_snapshot
    same_cv=mount(frozen.robot_joint_control_velocity_snapshot,cv.__globals__)
    vsource=selector.__globals__['ROBOT_JOINT_CUFF_JACOBIAN_VELOCITY']
    def sensor(plant,w,computed=None):
        # This is the frozen sensor-only view using the one measured helper.
        if (plant is not getattr(r,'view_d5',None) or plant.translational_velocity_feedback_source!=vsource
            or type(w.control_robot_q_rad) is not np.ndarray or type(w.control_robot_dq_rad_s) is not np.ndarray
            or not compatible(w.control_robot_q_rad,w.robot_q_rad) or not compatible(w.control_robot_dq_rad_s,w.robot_dq_rad_s)):
            require(computed is None,'NATIVE_ENCODER')
            r.robot_miss+=1
            return plant.control_feedback_velocity_snapshot(w),None
        a=plant._measured_robot_model
        require(a is r.track_robot is plant._control_velocity_robot_model and
            a.model._address==r.track_handle and a.data._address==r.track_data
            and type(plant).control_feedback_velocity_snapshot is selector
            and type(plant).robot_joint_control_velocity_snapshot is cv,'HELPER_CHANGED')
        if computed is None:
            snap,jac=same_cv(plant,w)
            bias=a.data.qfrc_bias
        else:
            twist,jac,bias=computed
            snap=cv.__globals__['RobotControlVelocitySnapshot'](
                sample_time_s=float(w.control_velocity_sample_time_s),
                linear_velocity_world_m_s=twist[:3].copy(),angular_velocity_world_rad_s=twist[3:].copy(),source=vsource)
            plant.last_robot_control_velocity_snapshot=snap
        if r.oracle:
            orig=selector(r.oracle_plant,w)
            require(compatible(snap,orig),'ENCODER_DIFFERENCE')
            m=r.oracle_plant._measured_robot_model
            m.set_configuration(w.robot_q_rad,w.robot_dq_rad_s)
            require(compatible(jac,m.rigid_offset_jacobian(plant.attachment_from_cuff.translation))
                and compatible(m.data.qfrc_bias,bias),'JACOBIAN_DIFFERENCE')
            r.robot_checked+=1
        r.robot_same+=1
        return snap,jac
    r.read_native=sensor
    fn=mount(frozen.build_stage5_loaded_execution_context,old.__globals__,read_once=sensor)
    closure=tuple(types.CellType(fn) if name=='original' else c for name,c in zip(wrap.__code__.co_freevars,wrap.__closure__))
    live=types.FunctionType(wrap.__code__,wrap.__globals__,wrap.__name__,wrap.__defaults__,closure)
    act['build_stage5_loaded_execution_context']=live
    # The cached entry is produced in the actual shadow command which
    # uses a module alias of the same build(). Install there too.
    import loaded_context_reuse
    r.bindings=loaded_context_reuse
    r.robot_same=r.robot_miss=r.robot_checked=0
    r.change=wrap,live
    if 'oracle' in sys.argv:r.mirror_robot=tier4.robot()
def install_geometry(r):
    cls=rigid.RigidTableReferenceEnvelopeV1
    f=cls.margins
    env=dict(f.__globals__,**inspect.getclosurevars(f).nonlocals)
    require(env['r'] is rigid and env['n'].table_margins and not hasattr(r,'margins'),'GEOMETRY_BINDING')
    energy=mount(frozen.original_constants,env)
    evaluate=mount(frozen.evaluate,env)
    def active():
        return (rigid.STAGE5_GEOMETRY,rigid.STAGE5_GEOMETRY.end_effector_from_cuff,
                rigid.SLEEVE_OUTER_RADIUS_M,rigid.SLEEVE_HALF_LENGTH_M,
                rigid.BED_HEIGHT_M,rigid.SHANK_RADIUS_M,rigid.THIGH_RADIUS_M)
    entries=[]
    debug='oracle' in sys.argv
    r.margins=info=dict(fast=0,old=0,rechecked=0,invalidated=0,refused=[])
    def values(obj):
        # Fingerprint exactly the envelope fields read by original_constants.
        # Both mutable lists and arrays may supply the reference z. Compare
        # bytes even for equal 0/-0. No conversion of an unsupported shape.
        t=obj.cuff_reference_translation_world_m
        if type(t) not in (list,tuple,np.ndarray) or len(t)!=3:return None
        if type(t) is np.ndarray and (t.dtype!=np.float64 or t.shape!=(3,)):return None
        raw=(obj.shank_length_upper_m,t[2],obj.registered_proximal_installation_gap_lower_m,obj.existing_shank_margin_m)
        if not all(type(v) in (float,int,np.float64) for v in raw):return None
        return (type(t),tuple(type(v) for v in raw),np.asarray(raw,'<f8').tobytes())
    def bind(obj):
        if len(entries)==2:return None
        inputs=active()
        try:sealed=pr.seal(obj.geometry,*inputs)
        except (TypeError,AttributeError,AssertionError) as ex:
            info['refused'].append(str(ex)[:100])
            entries.append((obj,None))
            return None
        params=energy(obj)
        require(params.shape==(22,) and np.isfinite(params).all(),'BAD_ORIGINAL_CONSTANTS')
        params=np.frombuffer(params.tobytes(),dtype=np.float64)
        control=values(obj)
        if control is None:entries.append((obj,None));return None
        pair=inputs,sealed,params,obj.geometry,control
        entries.append((obj,pair))
        return pair
    def matches(pair,self):
        old,graph,params,geom,stamp=pair
        a,b,c,d,e,g,h=old
        return (a is rigid.STAGE5_GEOMETRY and b is a.end_effector_from_cuff and
              c is rigid.SLEEVE_OUTER_RADIUS_M and d is rigid.SLEEVE_HALF_LENGTH_M and e is rigid.BED_HEIGHT_M and
              g is rigid.SHANK_RADIUS_M and h is rigid.THIGH_RADIUS_M and self.geometry is geom and
              guard6.same(graph) and values(self)==stamp)
    def margins(self,q):
        if type(self) is cls and type(q) is np.ndarray and q.dtype==np.float64:
            rows=q if q.ndim==2 else q[None,:]
            if rows.ndim==2 and rows.shape[1]==2 and np.isfinite(rows).all():
                if entries and self is entries[0][0]:pair=entries[0][1]
                elif len(entries)>1 and self is entries[1][0]:pair=entries[1][1]
                else:pair=None
                if pair and matches(pair,self):
                    out=evaluate(rows,pair[2])
                    info['fast']+=1
                    if debug:
                        golden=f(self,q)
                        require(out.keys()==golden.keys() and all(out[n].shape==golden[n].shape and
                             out[n].tobytes()==golden[n].tobytes() for n in out),'DYNAMIC_MARGINS')
                        info['rechecked']+=1
                    return out
                if pair:info['invalidated']+=1
        info['old']+=1
        return f(self,q)
    def pair_with(e):
        entries.clear()
        bind(P.envp)
        if e is not P.envp:bind(e)
        info['same_env']=e is P.envp
        info['bound']=len(entries)
    r.pair_with=pair_with
    r.restore_geom=f
    cls.margins=margins

def measure_geometry(r):
    share_robot(r)
    install_geometry(r)
Q=orig.native.QuinticHumanWaypointSchedule
V=rt._run_dev_a_active_recovery.__globals__['validate_activation']
A=V.__globals__
S=A['AdaptiveMechanicsScreenV22']
key=A['clearance_geometry_signature']
def vector(sample):
    return np.concatenate((sample.q_rad,sample.dq_rad_s,sample.ddq_rad_s2))

def exactjet(s,t,ref):
    if not np.isfinite(t) or t<0 or np.all(s.coefficients[:,1:]==0):
        return ref(s,t)
    q0,v0,q1,v1,T=s.start_q_rad,s.start_dq_rad_s,s.candidate.q_waypoint_rad,s.candidate.dq_waypoint_rad_s,s.duration_s
    if not np.array_equal(orig.native._quintic_coefficients(q0,v0,q1,v1,T),s.coefficients):
        return ref(s,t)
    # Initial and terminal accelerations of this constructor are zero.
    h,k=float(T).as_integer_ratio()
    r,p=float(min(t,T)).as_integer_ratio()
    a,b=r*k,p*h
    g=math.gcd(a,b);a//=g;b//=g
    rows=[np.empty(2) for _ in range(3)]
    for j in (0,1):
        ratios=[float(x[j]).as_integer_ratio() for x in (q0,v0,q1,v1)]
        common=max(y for x,y in ratios)
        x,u,y,v=(x*(common//d) for x,d in ratios)
        x*=k;y*=k;u*=h;v*=h
        d=y-x-u;e=v-u
        f=i=l=0;power=1
        for c in (6*d-3*e,-15*d+7*e,10*d-4*e,0,u,x):
            l=l*a+2*i*b
            i=i*a+f*b
            f=f*a+c*power
            power*=b
        den=common*(power//b)
        rows[0][j]=f/(den*k);rows[1][j]=i/(den*h);rows[2][j]=(l*k)/(den*h*h)
    return orig.native.ScheduledHumanReferenceSample(*rows)

def seal(x):return hashlib.sha256(pickle.dumps(x,protocol=5)).digest()

def source_key(b,c,s,screen):
    return (type(screen),seal(b),seal(c),seal(s),seal(screen))

class Paper:
    def __init__(self):self.pending=[]
    def write_text(self,text):
        self.pending.append(text)
        return len(text)
    def save(self):
        if self.pending:
            assert len(self.pending)==1
            (out/'identifier_off.json').write_text(self.pending[0])
class DeferJSON:
    """Only the unchanged JSON evidence, no execution data is constructed here."""
    def dumps(self,data,**kw):
        require(self.saved is None and kw==dict(indent=2) and data['identifier']=='OFF'
                and not data['fit_performed'] and data['sequence']==351,'OFF_EVIDENCE')
        self.saved=(data.copy(),kw)
        return 'queued'
    def flush(self,paper):
        if self.saved is not None:
            data,kw=self.saved
            assert paper.pending==['queued']
            paper.pending[0]=json.dumps(data,**kw)
    def __init__(self):self.saved=None

m=20
def apply(self, command, apply, *, source_sample_time_s, commit=None,
          catchup=True, prepared=None):
    # Do not invoke WallPhysicsSession.apply: its source expiration is wall
    # causal. A failed simulated write is rolled back before any step.
    receipt = prepared if prepared is not None else self.prepare_apply(
        command, source_sample_time_s=source_sample_time_s)
    if self.steps % self.sensor_steps != m % self.sensor_steps:
        raise RuntimeError("SCIENTIFIC_WRITE_OFF_GRID")
    if float(self.plant.data.time) - source_sample_time_s >= .100 - 1e-12:
        receipt["cancelled_before_write_reason"] = "STALE_SIMULATED_SOURCE_MAXIMUM_AGE"
        raise RuntimeError("STALE_SIMULATED_SOURCE_MAXIMUM_AGE")
    if receipt is not self.applied_commands[-1] or receipt['receipt_index']!=len(self.applied_commands)-1 or receipt['applied']:
        raise RuntimeError('NONUNIQUE_RECEIPT')
    old_ctrl = self.plant.data.ctrl.copy() if hasattr(self.plant.data, "ctrl") else None
    names = ("last_joint_torque", "last_unclipped_joint_torque", "last_force", "last_moment")
    old_fields = {name: getattr(self.plant, name).copy() for name in names
                  if hasattr(self.plant, name)}
    try:
        try:
            apply()
        except BaseException:
            if old_ctrl is not None:
                self.plant.data.ctrl[:] = old_ctrl
            for name, value in old_fields.items():
                setattr(self.plant, name, value)
            receipt["failed_write_rolled_back_before_physics"] = True
            raise
        receipt.update(applied=True, apply_ns=self.clock())
        self.active_receipt_index = receipt['receipt_index']
        receipt["conservative_activation_ns"] = receipt["apply_ns"]
        receipt["sensor_age_at_apply_ms"] = 1000.0 * (
            float(self.plant.data.time) - source_sample_time_s)
        receipt["host_sensor_age_at_apply_ms_profile"] = (
            receipt["apply_ns"] - receipt["source_capture_ns"]) / 1e6
        receipt["host_write_minus_effective_grid_ns"] = 0
        if commit is not None:
            commit(receipt)
    except BaseException as error:
        receipt["exception"] = f"{type(error).__name__}:{error}"
        error.applied_receipt = receipt
        raise
    finally:
        receipt["return_ns"] = self.clock()
    return receipt


def direct_apply(delay):
    require(delay==20,'INPUT_DELAY')
    return apply
