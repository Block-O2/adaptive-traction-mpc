from __future__ import annotations
from common import Box, Miss, base_apply, lab, now, np, os, out, require, planner, speed, store, worker, sys, traceback, types
from preparation import configure_reuse, direct_apply, entry_split, measure_geometry, setup_grid, symmetric_limit
from admission import execute_with
from native_lane import build_watch

import phase_jobs
import prepared as pr
from task import Task
from prefix import Front
def launch():
    # Fork before the session. No measurements are sent until a current qualifying request.
    planner.Pipeline.remote=True;planner.Pipeline.check=False;planner.channel.solve=phase_jobs.dispatch
    import rt_bus
    rt_bus.launch()
    proc=worker.Fixed(out.name)
    rt_bus.main_ready()
    os.sched_setaffinity(0,{int(os.environ['CPU_PAIR'].split(',')[0])})
    return proc

from lifecycle import Run

def prime(run,m,ticks,comparison):
    # Only load the frozen code. It still needs the new sample to compute a residual.
    import wrench_proxy
    chk=build_watch()
    with run.acquiring():
        proc=run.proc=launch()
    initial=entry_split()
    arm=execute_with(lambda *args:None)
    # Bind the real admission callback in the private function globals at handoff.
    return Box(proc=proc,initial=initial,fun=chk,arm=arm,limit=ticks,compare=comparison,m=m)

def process(loc,r,cls):
    run=r.owner
    a=None
    try:
        worker.apply_arm(5)
        run.task=cls.__new__(cls)
        run.task.__init__(loc,r)
        a=run.task
        a.run(r.proc,r.limit)
    except BaseException as ex:
        run.stop(ex)
        if a is not None:
            a.reason=str(ex)
            a.status='FAILED'
            # Diagnostic only, after stop. Includes the final rejected sample when available.
            def failed_state():
                t=a.actual.data
                store('stopped_state.json',dict(t=t.time,q=t.qpos,v=t.qvel,acc=t.qacc,ncon=t.ncon,
                    phase=a.clock.st.phase.value,steps=a.w.steps,trace_size=a.trace_size,
                    written=len(a.frames),fast=a.guard.fast[-1:] ))
                np.save(out/'partial.npy',a.engine.rec[:a.trace_size,:37])
            run.cleanup(failed_state)
            run.cleanup(store,'fault.json',dict(step=a.w.steps,error=str(ex),state=a.plant.data.time,
                unknown=a.slot.unknown,trace=traceback.format_exc(),history=a.d.get('last_execution_attempt')))
        raise
    finally:
        run.stop()
        run.shutdown_lane()
        run.cleanup(speed.end_frame)
        run.cleanup(worker.apply_arm,0)
        if a is not None:
            print('result',a.status,a.reason,a.w.steps,flush=True)
            run.cleanup(a.save)
def configure(cls,front,r):
    r.front=front
    def enter(loc):
        w=front.w
        if getattr(front,'pending_refused',False):
            require(not w.active and not front.engine.active and front.buffer is None and not front.unconfirmed,
                'BAD_REJECTION')
            store('blocked.json',dict(status='DENIED_BEFORE_TASK',n=w.steps,last_id=w.active_receipt_index,
              actual=loc['runtime']['active_recovery_result'],submitted=False,task_started=False))
            raise Miss('DENIED_BEFORE_TASK')
        front.entered=True;front.length=w.steps
        front.e['handoff_ns']=now()
        # Rebind the one port on the same plant and retain the actual parent.
        require(not front.engine.active and front.issued==front.joined,'FRONT_NOT_JOINED')
        if not getattr(r,"retain_lane",False):front.engine.close()
        w.apply=types.MethodType(base_apply,w)
        process(loc,r,cls)
    return enter

def simulate(cls=Task,front_type=Front):
    require('bat3c_stop' not in sys.modules and 'backup' not in sys.modules,'RETIRED_BRANCH')
    run=Run()
    try:
        m,ticks,mode=int(sys.argv[1]),int(sys.argv[2]),sys.argv[5]
        require(m==20 and mode in ('science','diagnostic','enforce'),'ARGUMENTS')
        with symmetric_limit() as hits:
            phase_jobs.worker_plant=lab.sensor_plant()
            initial=pr.static()
            r=prime(run,m,ticks,False)
            r.owner=run
            r.entry_bundle=initial
            r.apply=direct_apply(m)
            setup_grid(r)
            configure_reuse(r)
            r.oracle='oracle' in sys.argv
            r.spin=False
            r.retain_lane=True
            n=r.limit*20+20
            r.native_storage=np.empty((n,65)),np.empty((n,3),np.int64)
            for a in r.native_storage:a.fill(0)
            r.torque_hits=hits
            measure_geometry(r)
            # Load the private numeric context once before startup. No port access.
            from task_cpp_bridge import Assets
            r.asset_class=Assets
            from resident import prepare
            store('resident.json',prepare())
            front=run.front=front_type(m,mode,r.lib)
            front.resources=r
            front.proc=r.proc
            front.run(configure(cls,front,r))
    except BaseException as error:
        run.stop(error)
    finally:
        run.close()
        if 'rt_bus' in sys.modules:
            bus=sys.modules['rt_bus']
            if bus.client is not None:bus.client.close()
        run.cleanup(run.audit)
    if run.first is not None:
        if isinstance(run.first,Miss) and run.front.strict and not run.secondary:
            print('STRICT_REJECT',str(run.first),run.initial['step'])
        else:raise run.first
    return run
if __name__=='__main__':simulate()
