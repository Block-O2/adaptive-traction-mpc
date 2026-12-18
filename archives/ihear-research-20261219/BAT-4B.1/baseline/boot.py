"""Commission and recover a fresh plant along the original nominal session path."""
import os,sys,ast,types,inspect,textwrap,time,hashlib,json,csv,platform,traceback
from pathlib import Path
from types import SimpleNamespace as Box
from time import monotonic_ns as now,thread_time_ns as cpu
from contextlib import ExitStack
from unittest.mock import patch
out=Path(os.environ['CL_RUN'])
import run9,lab,stream8,upper,service6,rest7
import numpy as np,mujoco,baseline
from frozen_commissioning import archived_handoff
rt=lab.rt
def store(file,value):
    with (out/file).open('w') as h:json.dump(rt._jsonable(value),h,ensure_ascii=False,allow_nan=False,default=str)
def table(file,x):
    if not x:return
    with (out/file).open('w',newline='') as h:
        w=csv.DictWriter(h,fieldnames=list(dict.fromkeys(k for r in x for k in r)));w.writeheader();w.writerows(x)
def stamp():
    return dict(time_ns=now(),cpu=cpu(),load=Path('/proc/loadavg').read_text(),stat=Path('/proc/stat').read_text().splitlines()[:33],
     memory=Path('/proc/meminfo').read_text().splitlines()[:6],affinity=sorted(os.sched_getaffinity(0)),platform=platform.uname(),mu=mujoco.__version__,
     cpu_model=[x for x in Path('/proc/cpuinfo').read_text().splitlines() if x.startswith('model name')][:1],
     mhz=[x for x in Path('/proc/cpuinfo').read_text().splitlines() if x.startswith('cpu MHz')])
def fixed():
    os.sched_setaffinity(0,{int(os.environ['CPU_PAIR'].split(',')[0])})
    assert not sys.flags.optimize and os.environ.get('P5_ARM')=='C3' and 'P44_ID_ON' not in os.environ
    baseline.gate()
    assert rt is baseline.rt and lab.belief.sequence==351
    store('host.json',stamp())
prefix_adapter=None
def compilecase(callback,before=None):
    src=textwrap.dedent(inspect.getsource(rt._run_executed_case))
    target='    for step in range(maximum_steps + 1):'
    assert src.count(target)==1
    # Same entry hook as R2-N.3. Keep the actual plant, observation, runtime and preceding receipts.
    src=src[:src.index(target)]+'    return handoff(locals())\n'
    g=dict(rt._run_executed_case.__globals__,handoff=callback,
        _fit_and_replay_commissioning=archived_handoff(lab.case['sha256'],out/'identifier_off.json'))
    if before is not None:g['_run_dev_a_active_recovery']=before
    # Only the BAT channel may have an active asynchronous worker. The clipped
    # commissioning and recovery prefix submits synchronous requests exclusively.
    # Keep the exact lifecycle, without spawning a second unused process.
    epoch=rt._start_scientific_session_epoch
    def synchronous(*a,**kw):
        kw['process_worker']=False
        life=rt.ScientificPlanLifecycle(*a,**kw)
        def no_worker(*a,**kw):raise RuntimeError('UNEXPECTED_SECOND_WORKER')
        life.submit=no_worker
        return life
    source=textwrap.dedent(inspect.getsource(epoch))
    assert source.count('str(output_dir.resolve())')==1
    source=source.replace('str(output_dir.resolve())','run_identity').replace('    session = ScientificPhysicsSession(',
        '    run_identity = str(output_dir.resolve())\n    session = ScientificPhysicsSession(')
    ns_epoch=dict(epoch.__globals__,ScientificPlanLifecycle=synchronous)
    exec(compile('from __future__ import annotations\n'+source,'<fixed episode directory>', 'exec'),ns_epoch)
    g['_start_scientific_session_epoch']=ns_epoch[epoch.__name__]
    if prefix_adapter:src=prefix_adapter(src,g)
    exec(compile('from __future__ import annotations\n'+src,'<live commissioning and recovery>','exec'),g)
    # Lossless compression only in this run's private post-loop persistence. The
    # upstream routine writes the same destination before and after closing.
    log=rt.persist_runtime_artifacts
    code=textwrap.dedent(inspect.getsource(log))
    i=code.index('    (output_dir / "runtime_artifacts.json").write_text(')
    ns=dict(log.__globals__)
    code=code[:i]+"""    import gzip
    exported=_jsonable(payload)
    try:
        text=json.dumps(exported, allow_nan=False)
    except TypeError:
        def walk(t,key=''):
            if isinstance(t,(type(None),bool,str,int,float)):return
            if isinstance(t,dict):
                for k,v in t.items():walk(v,key+'/'+str(k))
            elif isinstance(t,(list,tuple)):
                for i,v in enumerate(t):walk(v,key+'/'+str(i))
            else:raise TypeError((key,type(t).__name__,str(t)[:80]))
        walk(exported)
        raise
    with gzip.open(output_dir / 'runtime_artifacts.json.gz','wt',compresslevel=1) as h:
        h.write(text)
"""
    exec(compile('from __future__ import annotations\n'+code,'<lossless persistence>','exec'),ns)
    runner=types.FunctionType(rt.run_executed_case.__code__,dict(rt.run_executed_case.__globals__,
         _run_executed_case=g['_run_executed_case'],persist_runtime_artifacts=ns[log.__name__]))
    runner.__kwdefaults__=rt.run_executed_case.__kwdefaults__
    return runner
def start(callback,before=None):
    fixed();par=baseline.params()
    assert par['execution_mode']=='SCIENTIFIC_SIMULATION' and not par['formal_qualification']
    assert par['autonomous_recovery_options']==lab.q0['autonomous_recovery_options']
    store('options.json',par['autonomous_recovery_options'])
    par['qualification_case']=lab.case['case']
    def forbid(*a,**kw):raise AssertionError('Identifier')
    with ExitStack() as stack:
        for obj,key in ((rt,'_fit_and_replay_commissioning'),(rt.CausalEffectiveGeometryEstimator,'attempt_fit'),
                        (rt.StateResidualBeliefUpdaterV22,'observe_dynamics')):
            stack.enter_context(patch.object(obj,key,forbid))
        run=compilecase(callback,before)
        print('commissioning from 0',now(),flush=True)
        result=run(out/'native',**par)
        store('end_host.json',stamp())
        return result
def proof(loc):
    d=loc['runtime'];w=d['wall_session'];p=d['plant'];b=loc['updater'].snapshot()
    assert w.scientific and w.steps>0 and b.sequence==351
    assert lab.model_key(b,loc['clearance'])==lab.key
    code=mujoco.mjtState.mjSTATE_INTEGRATION
    mj=np.empty(mujoco.mj_stateSize(p.model,code));mujoco.mj_getState(p.model,p.data,mj,code)
    q=d['active_recovery_result'];par=w.applied_commands[-1]
    meta=dict(time=p.data.time,steps=w.steps,active=w.active_receipt_index,records=len(w.applied_commands),model=b.sequence,
        history_tail=d['command_response_history'].rows[-1],reference=loc['reference_state'],succeeded=q['succeeded'],phase=loc['task_state'].phase.value,
        historical_initial_match=np.array_equal(mj,lab.o['integration']),state_sha=hashlib.sha256(mj.tobytes()).hexdigest(),
        estimate=loc['observation'].as_array(),prior=par,measurements=len(w.samples),limit_violations=w.limit_violations)
    assert not w.limit_violations and meta['succeeded'] and meta['phase']=='OUTBOUND'
    store('origin.json',meta);store('recovery.json',q)
    np.save(out/'origin.npy',mj)
    print('handoff',w.steps,par['receipt_index'],p.data.time,'model',b.sequence,meta['historical_initial_match'])
    return meta
def probe(loc):
    m=proof(loc);d=loc['runtime'];w=d['wall_session']
    for name,func in [('session',type(w)),('runtime',rt._run_executed_case),('recovery',rt._run_dev_a_active_recovery),
        ('plant',type(d['plant'])),('writer',type(d['plant']).apply_executable_command),('clock',type(loc['runtime']['sensor_task_clock'])),
        ('monitor',type(d['monitor'])),('guard',lab.pred.ScientificGuard),('execute',rt._execute_interval)]:
        (Path('data')/(name+'.txt')).write_text(inspect.getsource(func))
    store('runtime.json',{k:str(type(x)) for k,x in d.items()});store('locals.json',{k:str(type(x)) for k,x in loc.items()})
    print('sources',w.samples[-1],d['monitor'].latest.sample_timestamp_s)
    print('good',list(d['command_response_history'].rows[-1]))
    assert m['steps']==40200 and m['historical_initial_match']
    return m
if __name__=='__main__':start(probe)
