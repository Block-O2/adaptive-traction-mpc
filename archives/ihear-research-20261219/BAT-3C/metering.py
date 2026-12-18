"""Common probes, never change a command or a timestamp."""
import os,time,resource,gc,sys,functools,json
from pathlib import Path
import numpy as np
W=time.monotonic_ns
C=time.thread_time_ns
cold={}
gc_log=[]
def gc_event(event,info):
    gc_log.append((W(),event,info['generation']))
def reset():
    global fd
    fd=os.open('/proc/thread-self/schedstat',os.O_RDONLY)
reset()

def bracket():
    t=W();c=C()
    r=resource.getrusage(resource.RUSAGE_THREAD)
    a,b,d=map(int,os.pread(fd,128,0).split()[:3])
    return t,c,a,b,d,r.ru_nvcsw,r.ru_nivcsw,r.ru_minflt,r.ru_majflt
def mark(name):cold[name]=bracket()
def point(g,name):
    g.t.setdefault('marks',{})[name]=bracket()
def timed(g,fn,key):
    @functools.wraps(fn)
    def call(*a,**kw):
        z=g.t.get('components')
        if z is None:return fn(*a,**kw)
        cpu_probe=key not in ('physics_dense','monitor','dense') or g.t.get('step',0)%400==0
        c=C() if cpu_probe else 0
        t=W()
        try:return fn(*a,**kw)
        finally:
            wall=W()-t;cpu=C()-c if cpu_probe else 0
            if key in ('physics_dense','monitor','observer','tracking','target','split','capture','context','filter'):
                g.t.setdefault('spans',[]).append((key,t,wall,cpu))
            x=z.get(key)
            if x is None:x=z[key]=[0,0,0]
            x[0]+=wall;x[1]+=cpu;x[2]+=1
    return call
class LockProbe:
    def __init__(self,g,lock):self.g=g;self.lock=lock
    def __enter__(self):
        a=W();ret=self.lock.__enter__();d=W()-a
        x=self.g.t.setdefault('lifecycle_lock',[0,0,0])
        x[0]+=d;x[1]+=1;x[2]=max(x[2],d)
        return ret
    def __exit__(self,*a):return self.lock.__exit__(*a)
    def __getattr__(self,k):return getattr(self.lock,k)

def attach(g,level):
    import equivalent,drive,bridge,native_moving_transaction,physical_candidate,indexed_tx
    from traction_mpc_stage4 import safety_filter as sf
    for obj,attr,old in reversed(getattr(g,'restore_bindings',[])):setattr(obj,attr,old)
    g.restore_bindings=[]
    from traction_mpc_stage5 import loaded_execution as le
    for obj,names in [(g.tx.owner,['sample']),(g.tx,['_execute','_finish_failed']),(g.wall,['apply','source_ns']),
        (sf,['_nominal_wrenches']),(le.Stage5LoadedExecutionContext,['preview_command_batch'])]:
        for name in names:g.restore_bindings.append((obj,name,getattr(obj,name)))
    for mod in (drive,bridge,native_moving_transaction,physical_candidate,indexed_tx):
        if hasattr(mod,'model_key'):g.restore_bindings.append((mod,'model_key',mod.model_key))
    equivalent.activate(level,g)
    life=g.runtime['plan_lifecycle']
    if not isinstance(life._lock,LockProbe):life._lock=LockProbe(g,life._lock)
    def wrap(obj,attr,key):
        g.restore_bindings.append((obj,attr,getattr(obj,attr)))
        setattr(obj,attr,timed(g,getattr(obj,attr),key))
    # Baseline and branches start with unwrapped probe bindings.
    for mod in (drive,bridge,native_moving_transaction,physical_candidate,indexed_tx):
        if hasattr(mod,'model_key'):wrap(mod,'model_key','key')
    for obj,attr,k in [(g.tx,'_context','context'),(g.tx.owner,'sample','reference'),
          (g.runtime['contract'],'prepare','target'),(g.runtime['contract'],'command','tracking'),
          (g.runtime['monitor'],'update','split'),(g.runtime['authority'],'evaluate','authority'),
          (life,'records','book'),(g.wall,'prepare_apply','prepare'),(g.wall,'source_ns','source'),
          (g.wall,'capture','capture'),(g,'physical','monitor'),(g.plant,'step_native','physics_dense'),
          (sf,'_nominal_wrenches','nominal')]:
        wrap(obj,attr,k)
    # Underlying native step (before dense append) is in the original capture closure.
    import profiling
    fn=g.plant.step_native
    while hasattr(fn,'__wrapped__'):fn=fn.__wrapped__
    if fn.__name__=='capture':
        for k,cell in zip(fn.__code__.co_freevars,fn.__closure__ or ()):
            if k=='sample':wrap(cell,'cell_contents','dense')
    g.probe_level=level
def counts(g):
    return {k:[v.hits,v.misses] for k,v in g.adapters.items()}
def calibrate(out):
    class Fake:t={'components':{}}
    null=lambda:None
    hook=timed(Fake,null,'empty')
    cal={}
    for name,fn in [('bare',null),('wrapped',hook),('bracket',bracket)]:
        a=[]
        for i in range(201):
            c=C();t=W()
            for _ in range(100):fn()
            a.append([(W()-t)/100,(C()-c)/100])
        cal[name]=a[1:]
    (out/'calibration.json').write_text(json.dumps(cal))
def init(out):
    gc.callbacks.append(gc_event)
    calibrate(out)
    mark('entry')
    import epoch_profile
    old=epoch_profile.install
    def install(*a,**kw):
        mark('epoch_begin')
        try:return old(*a,**kw)
        finally:mark('epoch_end')
    epoch_profile.install=install
def finish(out):
    if gc_event in gc.callbacks:gc.callbacks.remove(gc_event)
    (out/'cold.json').write_text(json.dumps(cold,indent=1))
    (out/'gc.json').write_text(json.dumps(gc_log))
