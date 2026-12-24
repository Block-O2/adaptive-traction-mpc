"""One cold RT2 task per fresh interpreter. No fork or test-time updates."""
import os,sys,json,time,subprocess,traceback
from pathlib import Path
P=Path(__file__).resolve().parent
A=P.parent/'bl15_v1'
sys.path[:0]=[str(A)]
import physical as phys
from expanded import admit
import simulate as s, branch, proposal
from common import read,sha,dump,rt
import policy
import numpy as np

class Live(s.Panel):
    def __init__(self,job):
        super().__init__(dict(sites={}))
        self.controller=job['controller']
    def route(self,key,o):
        rec=self.events[-1]
        spec=self.controller
        if 'fixed' in spec:
            return phys.choose(spec['fixed'].get(self.site,'B'),o)
        if o['phase']!='RETURN':return dict(kind='B')
        t=time.perf_counter_ns()
        try:
            action,rec['raw']=policy.infer(o,spec['theta'],spec.get('phi'))
        finally:rec['inference_us']=(time.perf_counter_ns()-t)/1e3
        if spec.get('faults'):
            if self.site=='R3':return dict(kind='expanded',alpha=[.201,.1],scale=[1.,1.],extra=0)
            if self.site=='R4':return dict(kind='expanded',scale=[float('nan'),1.],extra=0)
            if self.site=='R5':raise RuntimeError('injected')
        return action
    def event(self,planner,kw):
        global counts
        counts={}
        result=super().event(planner,kw)
        self.events[-1]['calls']=counts
        return result

counts={}
def instrument():
    native=rt.TerminalSetHumanWaypointPlannerV1._evaluate
    def count(self,*aa,**kw):
        k='extra' if kw.get('label')=='bl15_dq' else 'native'
        counts[k]=1+counts.get(k,0)
        return native(self,*aa,**kw)
    rt.TerminalSetHumanWaypointPlannerV1._evaluate=count
    def audit(payload,obs,act,rec):
        t=time.perf_counter_ns()
        try:return admit(payload,obs,act,rec)
        finally:rec['admit_ms']=(time.perf_counter_ns()-t)/1e6
    branch.admission=audit

def config(job):
    h=job['human']
    if job['split'] in ['qualification','train']:
        assert h in ['D0','D1','D2']
        return phys.settings(h)
    assert job['split']=='validation' and h in ['U0','U1','U2']
    subprocess.run(['sha256sum','--quiet','-c','protocol/frozen.sha256'],check=True,cwd=P)
    assert job in read(P/'protocol/validation.json').values()
    args=s.c.settings(0,'dev',0)
    case=args['qualification_case']
    height,mass,k,d,t,b,f,x,z=read(P/'protocol/new.json')[h]
    case.update(case_key='bl2_'+h,evidence_category='bl2_frozen_validation')
    case['physical'].update(height_m=height,body_mass_kg=mass,
        passive_stiffness_nm_rad=[k,k],passive_damping_nms_rad=[d,d],
        thigh_length_scale=t,shank_length_scale=b,cuff_fraction_of_shank=f,hip_translation_xz_m=[x,z])
    return args

def run(queue,name):
    import mujoco,scipy
    job=read(Path(queue))[name]
    if job['split']=='validation':assert read(P/'protocol/validation.json')[name]==job
    args=config(job)
    out=P/'runs'/name
    out.mkdir()
    hook=Live(job)
    dump(out/'start.json',dict(argv=sys.argv,job=job,queue_hash=sha(Path(queue)),seed=0,
        epoch=time.time(),pid=os.getpid(),case=args['qualification_case'],source={f.name:sha(f) for f in P.glob('*.py')},
        runtime=sha(Path(rt.__file__)),python=sys.version,numpy=np.__version__,scipy=scipy.__version__,
        mujoco=mujoco.__version__,affinity=list(os.sched_getaffinity(0))))
    instrument()
    hook.install(out,args['runtime_capture'])
    start=time.monotonic()
    try:
        obj=rt.run_executed_case(out/'native',**args)
        result=dict(status=obj['status'],abort=obj.get('abort_reason'),task=obj.get('task'))
    except BaseException:
        result=dict(status='EXCEPTION',error=traceback.format_exc())
        print(result,flush=True)
    dump(out/'result.json',dict(**result,wall=time.monotonic()-start))
    try:hook.finish(result)
    except Exception:
        dump(out/'telemetry_failure.json',dict(error=traceback.format_exc(),events=hook.events))
        raise
    print(name,result['status'],time.monotonic()-start)
if __name__=='__main__':run(*sys.argv[1:])
