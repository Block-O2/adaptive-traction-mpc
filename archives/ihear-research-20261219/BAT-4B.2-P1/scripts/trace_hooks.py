"""Tracing side of the experiment only. No callbacks into the controller."""
import ctypes as C, os, csv, sys, json, time
from pathlib import Path
import numpy as np
p=Path(os.environ['CL_RUN'])
polls=[];untils=[];ready=False;lib=None
def label_before_worker():
    alias='p0_'+str(os.getpid())+'_'
    Path('/proc/thread-self/comm').write_text(alias+'M')
    os.register_at_fork(after_in_child=lambda:Path('/proc/thread-self/comm').write_text(alias+'W'))
def register(binary,worker):
    global ready,lib
    lib=binary
    lib.p0_init.restype=C.c_int
    lib.p0_steps.restype=lib.p0_cycles.restype=C.c_void_p
    tid=lib.p0_init()
    assert tid>0
    Path('/proc/self/task',str(tid),'comm').write_text('p0_'+str(os.getpid())+'_P')
    request=dict(phys=tid,main=os.getpid(),planner=worker,before=time.monotonic_ns())
    (p/'registration.json').write_text(json.dumps(request))
    if os.environ.get('P0_SCHED','1')=='1':
        (p/'registration.json').rename(p/'sched.request')
        deadline=time.monotonic()+20
        while not (p/'sched.ready').exists():
            if time.monotonic()>deadline:raise RuntimeError('SCHED_NOT_READY_BEFORE_EPOCH')
            time.sleep(.01)
    ready=True
def export():
    if not ready:return
    if (p/'sched.request').is_file():(p/'sched.stop').touch()
    def store(n,addr,rows,ncol):
        m=np.ctypeslib.as_array(C.cast(addr,C.POINTER(C.c_longlong)),shape=(rows*ncol,)).reshape(rows,ncol)
        ids=np.flatnonzero(m[:,0])
        np.save(p/(n+'.npy'),m[:int(ids[-1])+1] if len(ids) else m[:0])
    store('pacing',lib.p0_steps(),120000,6)
    store('sync',lib.p0_cycles(),6000,24)
    for n,k,q in [('collect','idx target source eligible begin cpu0 finish cpu1 success',polls),('waits','deadline begin slept returned end',untils)]:
        with (p/(n+'.csv')).open('x',newline='') as h:
            f=csv.writer(h);f.writerow(k.split());f.writerows(q)
