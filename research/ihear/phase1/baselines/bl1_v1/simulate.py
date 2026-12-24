"""BL1 isolated workers. Never alter RT2, BL0 files, or simulation clocks."""
import os, sys, json, time, hashlib, traceback, subprocess, copy
from pathlib import Path
P=Path(__file__).resolve().parent
B=P.parent/'bl0_v1'
os.environ['BL0_HOME']=str(P)
sys.path.insert(0,str(B))
import common as c, branch, proposal
import numpy as np
from common import dump, read, sha
from choices import suggest

def cases():
    base=read(c.CONTRACT)['cases']
    cfg=read(P/'protocol/parameters.json')
    rows={}
    for h,v in cfg.items():
        case=copy.deepcopy(base[v if type(v)==int else 0]['case'])
        if isinstance(v,list):
            height,mass,k,d,t,s,f,x,z=v
            case.update(case_key='bl1_'+h,evidence_category='bl1_simulation')
            case['physical'].update(height_m=height,body_mass_kg=mass,
                passive_stiffness_nm_rad=[k,k],passive_damping_nms_rad=[d,d],
                thigh_length_scale=t,shank_length_scale=s,cuff_fraction_of_shank=f,hip_translation_xz_m=[x,z])
        rows[h]=dict(split={'D':'development','V':'validation','H':'sealed'}[h[0]],case=case)
    return rows

def config(h,split):
    cohort=read(P/'protocol/cohort.json')
    if h not in cohort or split!=cohort[h]['split'] or split not in ('development','validation'):
        raise ValueError('unauthorized split')
    if split=='validation':
        subprocess.run(['sha256sum','--check','--quiet','protocol/validation.sha256'],check=True,cwd=P)
    assert cohort==cases()
    args=c.settings(1 if h=='D1' else 0,'dev',0)
    args['qualification_case']=cohort[h]['case']
    return args

_strict_transition=branch.transition
def recorded_transition(trace,start,end):
    try:
        return _strict_transition(trace,start,end)
    except ValueError as error:
        if 'missing physical intervals' not in str(error):raise
        # Telemetry only. Never infer cost, patch the clock or affect a controller decision.
        samples=[(row['time_s'],row.get('physics_steps'),row.get('terminal_boundary_node'))
                 for row in trace if row['stage']=='TASK' and start-1e-9<=row['time_s']<end-1e-9]
        print('UNRANKED_INTERVAL',start,end,len(samples),flush=True)
        return dict(start=start,end=end,dt=end-start,n=len(samples),JF=None,JM=None,reward=None,
                    interval_error=str(error),samples=samples)

class Panel(branch.Hook):
    def install(self,out,capture):
        branch.transition=recorded_transition
        super().install(out,capture)

    def __init__(self,job):
        super().__init__('B')
        self.plan=job.get('prefix',{})
        self.forks=job['sites']
        self.counts={}
    def event(self,planner,kw):
        phase=kw['phase'].value
        self.counts[phase]=self.counts.get(phase,0)+1
        self.site=phase[0]+str(self.counts[phase])
        if not self.child and self.site in self.forks:
            self.sites[len(self.events)]=self.forks[self.site]
        # Hook calls this only on a deep copy of the BL0 preview, under its 50ms alarm.
        branch.policy=self.route
        result=super().event(planner,kw)
        self.events[-1]['site']=self.site
        return result
    def route(self,key,obs):
        if key!='B':
            self.plan=key if key.startswith('seq') else {self.site:key}
        row=self.events[-1]
        row['commit']=self.plan
        action,detail=suggest(self.plan,self.site,obs)
        row['decision']=detail
        return action

def run(queue,name):
    import mujoco,scipy
    job=read(Path(queue))[name]
    h=job['human']
    assert job['split']==('validation' if h.startswith('V') else 'development')
    args=config(h,job['split'])
    out=P/'runs'/name
    out.mkdir()
    hook=Panel(job)
    dump(out/'start.json',dict(argv=sys.argv,job=job,queue_hash=sha(Path(queue)),seed=0,
        epoch=time.time(),pid=os.getpid(),case=args['qualification_case'],source={f.name:sha(f) for f in P.glob('*.py')},
        runtime=sha(Path(c.rt.__file__)),python=sys.version,numpy=np.__version__,scipy=scipy.__version__,
        mujoco=mujoco.__version__,affinity=list(os.sched_getaffinity(0))))
    hook.install(out,args['runtime_capture'])
    start=time.monotonic()
    try:
        s=c.rt.run_executed_case(out/'native',**args)
        result=dict(status=s['status'],abort=s.get('abort_reason'),task=s.get('task'))
    except BaseException:
        result=dict(status='EXCEPTION',error=traceback.format_exc())
        print(result,flush=True)
    dump(hook.out/'result.json',dict(**result,wall=time.monotonic()-start))
    hook.finish(result)
    print(name,result['status'],time.monotonic()-start)
    if result['status']=='EXCEPTION':raise RuntimeError(result['error'])

if __name__=='__main__':
    if sys.argv[1]=='register':
        dump(P/'protocol/cohort.json',cases())
        for h in cases():
            for split in ['development','validation','sealed']:
                if split==cases()[h]['split'] and split!='sealed':continue
                try:config(h,split)
                except ValueError:continue
                raise AssertionError(h)
        print('split checks passed')
    else:run(*sys.argv[1:])

