"""Single-process launcher. Each lane gets a fresh interpreter and output tree."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
import time
import traceback

root = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("tag")
parser.add_argument("arm", choices=["B", "P"])
parser.add_argument("--host", action="store_true")
parser.add_argument("--fast", action="store_true")
parser.add_argument("--profile", action="store_true")
parser.add_argument("--process",action="store_true")
parser.add_argument("--v2",action="store_true")
parser.add_argument("--prestage",action="store_true")
parser.add_argument("--native",action="store_true")
parser.add_argument("--paced",action="store_true")
parser.add_argument("--miss",type=float)
parser.add_argument("--case", type=int, default=0)
parser.add_argument("--scheduled",action="store_true")
parser.add_argument("--candidate42",action="store_true")
parser.add_argument('--provider', choices=['D1','MPC'])
parser.add_argument('--ticks', type=int)
args = parser.parse_args()
if args.arm!='P' or args.host or args.process or args.prestage or args.scheduled or args.paced or args.provider or args.miss:
    parser.error('R2-N synchronous Scientific simulation only')
if os.environ.get('P5_ARM', 'C3') not in ('C2','C3') or os.getenv('P44_ID_ON'):
    parser.error('R1 requires C2 or C3, Identifier OFF')
evidence = Path(os.environ.get("P43_DATA",root)) / "measurements" / args.tag
evidence.mkdir(parents=True, exist_ok=False)
sys.path.insert(0, str(root / "controller"))
import baseline
from baseline import rt

sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(name, value):
    (evidence / name).write_text(json.dumps(value, default=str, indent=1))

if args.tag.startswith('sci_matrix') or args.tag=='B_science':
    import archive42
    archive42.install(rt)
original = baseline.params
capture = {}
def params():
    opts = original()
    opts["runtime_capture"] = capture
    if args.host:
        opts["execution_mode"] = "REALTIME_CHARACTERIZATION"
    return opts
baseline.params = params
if args.fast:
    os.environ["PILOT41_FAST"]="1"
    import optimize
    optimize.install()
if args.prestage:
    assert args.host and args.fast and args.process
    os.environ["PILOT41_PRESTAGE"]="1"
if args.native:
    import side_native
    side_native.install(args.host)
if args.scheduled or args.candidate42:
    import fast42
    fast42.install()
if args.scheduled:
    os.environ['P42_WARM']='1'
    os.sched_setaffinity(0,{2,6,8,10})
    import scheduled_drive
    import dense_probe,score,owner_cache42,traceback,scheduled42
    import profiling,resource_execution,model_transaction,light_transaction,geometry41,fast42
    import concurrent.futures.thread
    from time_adapter import from_scheduler
    sys.modules['light_drive']=scheduled_drive
if args.paced:
    assert args.native and args.host
    import paced
    paced.install()
    os.environ["PILOT41_PACED"]="1"
if args.tag.startswith("sci_"):
    import pickle
    import light_policy
    snapshots=[]
    decision=light_policy.LocalPolicy.decide
    def snapshot(self,**kw):
        snapshots.append(pickle.dumps(kw,protocol=5))
        return decision(self,**kw)
    light_policy.LocalPolicy.decide=snapshot
if args.arm=="P":
    from optimize import instrument_requests
    instrument_requests()
if args.process:
    import isolated_worker,light_transaction,dense_probe
    if args.host and not args.scheduled:
        import host_start
        host_start.install()
    os.environ["PILOT41_PROCESS"]="1"
    from exact_cache import install as memoize
    memoize()
    from original_exact_sampler import install as exact_sampler
    exact_sampler()
    isolated_worker.start()
    if args.scheduled:
        from concurrent.futures import ThreadPoolExecutor
        scheduled_drive.bridge=ThreadPoolExecutor(1,thread_name_prefix='planner')
        scheduled_drive.bridge.submit(time.monotonic_ns).result()
if args.profile:
    import cProfile
    profiler = cProfile.Profile()
    profiler.enable()
if args.provider:
    assert args.arm=="B" and args.host and args.native and args.fast and args.candidate42
    import shutil
    for name in ('reference43.py','grid43.py','bind43.py','launch.py','baseline_run.py'):
        shutil.copyfile(root/name,evidence/name)
    os.environ["P43_PROVIDER"]=args.provider
    import bind43, reference43
    reference43.prepare(args.provider)
    import archive42
    archive42.install(rt)
tic = time.monotonic_ns()
try:
    if args.arm == "B":
        sys.argv = ["baseline_run.py", str(args.case), args.tag, "profile"]
        runpy.run_path(str(root / "baseline_run.py"), run_name="__main__")
    else:
        sys.argv = ["run_light.py", args.tag, os.environ.get('P5_ARM','C3'), "--case", str(args.case)]
        sys.argv += ["--host", "--async-owner"] if args.host else ["--epoch-profile", "cached"]
        if args.ticks is not None:sys.argv.extend(['--ticks',str(args.ticks)])
        if args.process and not args.host:sys.argv.append("--async-owner")
        if args.miss is not None:sys.argv.extend(["--miss-at",str(args.miss)])
        runpy.run_path(str(root / "controller/run_light.py"), run_name="__main__")
except Exception:
    save("exception.json", traceback.format_exc())
finally:
    end = time.monotonic_ns()
    if os.getenv('P5_SERVICE'):
        from service5 import records
        save('service5.json',records)

    if args.provider:
        if os.getenv('P44_GC'):
            import gc,resource
            if reference43.gc_callback in gc.callbacks:gc.callbacks.remove(reference43.gc_callback)
            if reference43.gc_initial:gc.enable()
            save('gc44.json',dict(mode=os.getenv('P44_GC'),pauses=reference43.gc_pauses,
                 peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
        reference43.worker.service.shutdown(cancel_futures=True)
        for row,future in reference43.jobs:
            if future.done() and not future.cancelled() and 'worker_end' not in row:
                try:
                    _,err,begin,finish=future.result()
                    row.update(worker_start=begin,worker_end=finish,error=err,postmortem_only=True)
                except Exception as err:
                    row.update(error=repr(err),postmortem_only=True)
        import pickle
        with (evidence/"requests44.pkl").open("wb") as snap:
            pickle.dump(reference43.snapshots,snap,protocol=5)
        save("provider.json",rt._jsonable(reference43.events))
        from profiling import report
        save("timings43.json",report())
        save("last_attempt43.json",rt._jsonable(capture.get("runtime",{}).get("last_execution_attempt",{})))
    if args.tag.startswith("sci_"):
        with (evidence/"inputs.pkl").open("wb") as file:pickle.dump(snapshots,file,protocol=5)
    if args.process:
        isolated_worker.service.shutdown(cancel_futures=True)
        save("ipc.json",isolated_worker.history)
    if args.profile:
        profiler.disable()
        profiler.dump_stats(str(evidence / "execution.prof"))
    runtime = capture.get("runtime", {})
    wall = runtime.get("wall_session")
    save("start_checks.json",runtime.get("pilot41_start_checks",[]))
    modules = {k: [m.__file__, sha(m.__file__)] for k,m in sys.modules.copy().items()
               if getattr(m,"__file__",None) and k in ("control","reference","force","baseline","light_drive","light_policy","light_packet","exact_cache","epoch_profile",rt.__name__)}
    save("execution.json", dict(args=vars(args), start_ns=tic, end_ns=end, modules=modules,
         affinity=sorted(os.sched_getaffinity(0)), threads={k:os.getenv(k) for k in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS")},
         phases=getattr(wall,"phase_records",[]), epoch_ns=getattr(wall,"epoch_ns",None),
         wall_end_ns=getattr(wall,"end_ns",None), steps=getattr(wall,"steps",0)))
    if wall and args.host:
        import gzip
        with gzip.open(evidence/"wall.json.gz","wt") as f:
            json.dump(rt._jsonable(wall.record()), f)
