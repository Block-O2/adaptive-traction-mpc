"""RT2 harness. All input paths are read-only. Each run has a fresh output."""
import os, sys, json, hashlib, random, time, traceback
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
R=(Path(__import__('os').environ['IHEAR_ROOT'])/'core')
L=R/'research/local_studies'
T=L/'ihear_lab_stage1_rt2_v1'
H=Path(os.environ.get('BL0_HOME',str(HERE/'output')))
sys.path.insert(0,str(T))
from env_rt2 import CONTRACT,read,sha,save
from traction_mpc_stage5.full3d_adaptive_integration_v1 import runtime as rt
SPLITS={'dev':[0,1],'val':[2],'test':[3]}
def dump(path,obj):
    with path.open('x') as f:
        json.dump(obj,f,indent=1,ensure_ascii=False,default=lambda a:a.tolist() if hasattr(a,'tolist') else str(a))
def settings(i,split,seed):
    if i not in SPLITS[split]:raise ValueError("split violation")
    c=read(CONTRACT);case=c['cases'][i]
    for path,digest in [(R/case['path'],case['sha256']),(R/c['options_path'],c['options_sha256']),
        (Path(rt.__file__),'091e839bf4a5496c65c66cdb6e3ded33dc99f10ce9edaba7cf8da4b9937079ee')]:
        if sha(path)!=digest:raise ValueError(str(path))
    random.seed(seed);np.random.seed(seed)
    return dict(qualification_case=case['case'],qualification_arm='commissioning_only',simulate_planning_latency=True,
        formal_qualification=False,dev_a_recovery=True,dev_c_bumpless_transfer=False,dev_d_rigid_table_reference=True,
        autonomous_recovery_options=read(R/c['options_path']),task_timeout_s=30.,runtime_capture={},
        execution_mode='SCIENTIFIC_SIMULATION',scientific_host_delay_s=0.,session_context={})
def execute(name,i,split,seed=0,hook=None):
    import scipy,mujoco
    out=H/'runs'/name
    out.mkdir(parents=True,exist_ok=False)
    args=settings(i,split,seed)
    dump(out/'start.json',dict(argv=sys.argv,case=i,split=split,seed=seed,epoch=time.time(),pid=os.getpid(),
        runtime=rt.__file__,source={str(p):sha(p) for p in HERE.glob('*.py')},python=sys.version,
        numpy=np.__version__,scipy=scipy.__version__,mujoco=mujoco.__version__,affinity=list(os.sched_getaffinity(0))))
    if hook:hook.install(out,args['runtime_capture'])
    t=time.monotonic()
    try:
        s=rt.run_executed_case(out/'native',**args)
        result=dict(status=s['status'],abort=s.get('abort_reason'),task=s.get('task'))
    except BaseException:
        result=dict(status='EXCEPTION',error=traceback.format_exc());print(result,flush=True)
    dest=hook.out if hook else out
    dump(dest/'result.json',dict(**result,wall=time.monotonic()-t))
    if hook:hook.finish(result)
    print(dest,result['status'],time.monotonic()-t,flush=True)
if __name__=='__main__':
    execute(sys.argv[1],int(sys.argv[2]),sys.argv[3])
