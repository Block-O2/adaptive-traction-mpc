"""Live transition with early proof of constant inputs and no early TASK rights.
An unchanged current M0 residual, 5-point inspection, measured observation,
dwell, prewrite and native checks are still mandatory on this boundary.
"""
from close_parent import *
import quick,seam
from contextlib import contextmanager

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
    (out/'raw_boundary.txt').write_text(inspect.getsource(rt._capture_boundary))
    (out/'calibration.txt').write_text(inspect.getsource(backup.code.RobotCuffSensor))
    (out/'m0.txt').write_text(inspect.getsource(upper.measured_residual))
    (out/'guard_raw.txt').write_text(inspect.getsource(P.ScientificGuard.write))
    (out/'origin_tracking.txt').write_text(inspect.getsource(speed.hw))
    (out/'load_raw.txt').write_text(inspect.getsource(speed.le))
    (out/'stop_raw.txt').write_text(inspect.getsource(backup.code.RobotStop))
    (out/'filter_raw.txt').write_text(inspect.getsource(speed.sf))

class ContextPrep:
    def preassemble(self,h,b,c):
        super().preassemble(h,b,c)
        r=self.resources;p=self.p;w=self.w;d=w.runtime
        # No real-time command, writer, step, supervisor, task state or grant.
        # Only resolve static geometry, same constants as ScientificGuard.
        g=P.ScientificGuard.__new__(P.ScientificGuard)
        g.plant=p;g.wall=w;g.spec=self.tspec;g.env=c.envelope;g.config=self.conf
        g.rom=np.array(g.spec.q_bounds_rad).copy()
        g.rom[:,0]=np.maximum(g.rom[:,0],d['model'].q_min_rad)
        g.rom[:,1]=np.minimum(g.rom[:,1],d['model'].q_max_rad)
        g.ids=[p.model.geom(k).id for k in g.parts]
        g.size=p.model.geom_size[g.ids,:2]
        g.capsules=p.model.geom_type[g.ids]==mujoco.mjtGeom.mjGEOM_CAPSULE
        r.layout=g; r.view=None
        r.frozen_prep=pr.seal(g.rom,g.spec,d['model'])
        r.guard_load_limits=g.config['cuff_force_limit_n'],g.config['cuff_moment_limit_nm']
        r.pre_watch=NativeWatch(g,r.fun,1,False)
        require(bytes(r.pre_watch.data)==bytes(self.engine.watch),'PREPARED_NATIVE_DATA')
        r.case0=d['measurement_layer'].case
        r.view=backup.code.RobotCuffSensor(p,r.case0)
        self.e['setup_layout']=now()
class Initial(ContextPrep,First):pass
class InitialLoad(ContextPrep,FirstLoad):pass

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
class LeanEntry(Closed):
    def __init__(self,loc,r):
        original=(seam.Delayed,P.ScientificGuard,quick.NativeWatch,backup.code.RobotCuffSensor)
        def cuff(p,case):
            require(p is r.layout.plant and case is r.case0 and r.view.case==replace(case,preprocessing_enabled=False) and r.view.layer is None,'CUFF_ID')
            return r.view
        def predict(m):
            require(m==r.m==20 and r.first_pred.span==.005,'PREDICT_SHIFT')
            return r.first_pred
        try:
            seam.Delayed=predict
            P.ScientificGuard=guard_factory(r)
            quick.NativeWatch=monitor_factory(r)
            backup.code.RobotCuffSensor=cuff
            super().__init__(loc,r)
        finally:
            seam.Delayed,P.ScientificGuard,quick.NativeWatch,backup.code.RobotCuffSensor=original
    def entry(self,f):
        e=self.event
        e['entry_start_ns']=now()
        p=super().entry(f)
        require(self.resources.key_reads==2,'ENTRY_CHECK_COUNT')
        e['entry_ns']=now()
        return p
    def save(self):
        super().save()
        store('bind.json',dict(checks=self.resources.key_reads,reads=self.watch.n,receipt=self.first))
def experiment(cls=LeanEntry,front=Initial,exposed=InitialLoad,prepare=identity_setup):
    if 'exposure' in sys.argv:
        def stage(r):prepare(r);prepare_edge(r)
        with private_servo(float(sys.argv[7])):whole(cls,exposed,stage)
    else:whole(cls,front,prepare)
if __name__=='__main__':experiment()
