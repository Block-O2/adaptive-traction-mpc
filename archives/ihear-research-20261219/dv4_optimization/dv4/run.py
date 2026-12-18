"""Offline scientific experiment. Read frozen sources and isolate writes per run."""
import hashlib, json, os, sys, time
from pathlib import Path
D=Path(__file__).resolve().parent
R=Path('/home/research/coding/adaptive-traction-mpc-learning')
U=R/'research/local_studies'
H=U/'ihear_lab_stage1h_v1'
G=U/'ihear_lab_stage1g_v1'
def main():
    arm, tag=sys.argv[1:]
    assert arm in ('baseline','fast','cache','ranked','runtime','terminal')
    assert tag.isidentifier()
    out=D/'runs'/tag
    out.mkdir(parents=True,exist_ok=False)
    def dump(p,x): (out/p).write_text(json.dumps(x,indent=2))
    dump('STATE.json',{'physics_attempts':[]})
    sys.path.insert(0,str(G))
    import bootstrap,stage1g_driver
    from traction_mpc_stage5.full3d_adaptive_integration_v1 import runtime
    ticks=[]; plans=[]
    capture=runtime._capture_boundary
    def timed_capture(rt,*a,**kw):
        ticks.append((time.perf_counter_ns(),float(rt['plant'].data.time)))
        return capture(rt,*a,**kw)
    runtime._capture_boundary=timed_capture
    if arm!='baseline':
        import fast
        fast.install(arm)
        if arm in ('runtime','terminal'):
            import runtime_cache; runtime_cache.install()
        if arm=='terminal':
            import terminal_search;terminal_search.install()
        if arm=='ranked':
            import ranked; ranked.install()
    opt=stage1g_driver.optimize
    def timed_opt(**kw):
        t=time.perf_counter_ns()
        try: return opt(**kw)
        finally: plans.append((kw['epoch_s'],t,time.perf_counter_ns()))
    stage1g_driver.optimize=timed_opt
    source=(H/'stage1h_runner.py').read_text().split("if __name__=='__main__':")[0]
    source=source.replace("(H/'STATE.json')",repr(out/'STATE.json').replace('PosixPath','Path'))
    dump('experiment.json',dict(arm=arm,tag=tag,runner_sha256=hashlib.sha256(source.encode()).hexdigest(),affinity=sorted(os.sched_getaffinity(0)),threads={k:os.getenv(k) for k in ['OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS']},code={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in D.glob('*.py')},mode='SCIENTIFIC_SIMULATION',prefix_in_wall=True))
    ns={};exec(compile(source,'<isolated-stage1h>','exec'),ns)
    sys.argv=['run',str(out),'full']
    t=time.perf_counter()
    try: ns['main']()
    finally: dump('wall.json',dict(ticks=ticks,plans=plans,outer=time.perf_counter()-t))
    if arm in ('runtime','terminal'):dump('cache_stats.json',dict(runtime_cache.stats))
    if json.loads((out/'RESULT.json').read_text())['status']!='COMPLETE': raise SystemExit(2)

if __name__=='__main__': main()
