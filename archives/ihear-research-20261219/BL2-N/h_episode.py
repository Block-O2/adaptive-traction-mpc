"""One cold event-level task. Reuses the frozen scientific RT2 worker, audit and serializer."""
from episode_n import *
from h_policy import EventPolicy,suggest,SPAN
from objective import COMP,cost
class Learned(bl.Live):
    def __init__(self,j):
        super().__init__(dict(controller={'fixed':{}}))
        assert sha(j['weights'])==j['hash']
        self.pi=EventPolicy(j['weights'],j.get('seed',0))
        self.j=j
    def route(self,key,o):
        if o['phase']=='HOLD':return dict(kind='B')
        assert o['phase'] in ('OUTBOUND','RETURN')
        act,r=suggest(self.pi,o,self.j)
        self.events[-1]['h_sample']=r
        return act
def reduce(j,n,raw,s,hook):
    rows=[e for e in hook.events if 'h_sample' in e]
    missing=[e['site'] for e in hook.events if not e['site'].startswith('H') and 'h_sample' not in e]
    if not rows:
        assert not s['verified']
        return dict(no_action=True,missing=missing)
    task=[t for t in raw['trace'] if t['stage']=='TASK']
    receipts={round(r['start_physics_s']*4000):r for r in raw['wall_physics']['command_receipts'] if r['applied']}
    task=[t for t in task if round(t['time_s']*4000) in receipts and receipts[round(t['time_s']*4000)]['native_steps']>0]
    ok=s['verified']
    if not task:
        assert not ok
        return dict(no_action=True,missing=missing)
    if ok:
        with np.load(R/n/'native/trace.npz') as z:
            ix=np.flatnonzero(z['stage']=='TASK')
            t=z['time_s'][ix]
            dt=np.diff(t)
            assert len(dt)==len(task) and np.allclose(dt,.005,rtol=0,atol=1e-9)
            x=z['evaluation_only_human_state_rad_rad_s'][ix]
            err=np.degrees(x[:-1,:2]-z['reference_q_rad'][ix[:-1]])
            acc=np.diff(x[:,2:],axis=0)/dt[:,None]
            jerk=np.vstack((np.zeros(2),np.diff(acc,axis=0)/(.5*(dt[1:]+dt[:-1]))[:,None]))
            force=z['physical_cuff_force_world_n'][ix]
            rate=np.linalg.norm(np.diff(force,axis=0)/dt[:,None],axis=1)
            force=force[:-1];mom=z['physical_cuff_moment_world_nm'][ix[:-1]]
            phase=z['task_phase'][ix[:-1]]
            assert abs(np.linalg.norm(force,axis=1)@dt-s['phases']['TASK']['jf'])<1.e-7
            assert abs(np.linalg.norm(mom,axis=1)@dt-s['phases']['TASK']['jm'])<1.e-7
    else:
        dt=np.array([receipts[round(t['time_s']*4000)]['native_steps']*.00025 for t in task])
        column=lambda k:np.array([t[k] for t in task])
        force=column('cuff_force_world_n');mom=column('cuff_moment_world_nm');phase=column('task_phase')
        x=column('estimated_state');err=np.degrees(x[:,:2]-column('q_ref_rad'))
        jerk=np.zeros_like(err);rate=np.zeros(len(task))
        if len(task)>2:jerk[2:]=np.diff(x[:,2:],axis=0,n=2)/.005**2
        if len(task)>1:rate[1:]=np.linalg.norm(np.diff(force,axis=0),axis=1)/.005
    times=np.array([t['time_s'] for t in task])
    ids=np.rint((np.array([e['source'] for e in rows])-times[0])/.005).astype(int)
    assert np.all(np.diff(ids)>0) and ids[0]>=0
    # No causal action for commissioning. If an initial preview failed, keep that prefix as well.
    ids[0]=0
    if ok:assert ids[-1]<len(times)
    ids=np.minimum(ids,len(times))
    tm=np.diff(np.r_[np.cumsum(np.r_[0.,dt])[ids],dt.sum()])
    decisions={x['timing_request_id']:x for x in raw['task_decisions']}
    outcome=[];motion=[];real=[];delta=[]
    for e in rows:
        d=decisions.get(e['request'],{})
        a=e.get('expansion',{})
        accepted=bool(e['gate']=='certified' and d.get('plan_activated') and d.get('executed_label')=='bl15_dq')
        outcome.append(accepted)
        if accepted:
            assert np.allclose(d['executed_action_delta_q_rad'],a['delta'],rtol=0,atol=1.e-10)
            diff=np.array(a['actual'][:4])-np.array(a['B'][:4])
            velocity=np.array(a.get('v',[0,0]))-np.array(a.get('v_native',[0,0]))
            assert np.isfinite(np.r_[diff,velocity]).all()
        else:diff=np.zeros(4);velocity=np.zeros(2)
        motion.append(diff);real.append(velocity)
        delta.append(np.r_[diff[:2]/(.05*SPAN),diff[2:]/np.array([.30,.30])])
    if j['split']=='train':ref=base(j['h'],j['noise'])
    elif j['split']=='test':ref='test_B_'+case_key(j['h'],j['noise'])
    elif j['split']=='dev':ref='dev_B_'+j['h']
    else:ref='off'
    b=summary(ref)['phases']
    physical,div=cost(dt,force,mom,phase,err,jerk,rate,np.zeros((len(dt),2)),b,ok,s.get('phases'))
    bins=np.vstack([physical[l:r].sum(0) for l,r in zip(ids,np.r_[ids[1:],len(dt)])])
    bins[:,:10]*=div
    bins[:,8]=.005*tm/b['TASK']['time']*np.mean(np.diff(delta,axis=0,prepend=np.zeros((1,4)))**2,axis=1)
    bins[:,:10]/=max(1.,bins[:,:10].sum()/6.)
    rew=-bins.sum(1)
    dat={k:np.array([a['h_sample'][k] for a in rows]) for k in rows[0]['h_sample']}
    end='success' if ok else ('deadline' if any(k in str(s.get('reason')).upper() for k in ('TIMEOUT','DEADLINE','EXPIRED')) else 'protection_or_failure')
    obs=dat['observation']
    np.savez_compressed(R/n/'h_rollout.npz',**dat,next_observation=np.vstack([obs[1:],np.zeros_like(obs[:1])]),
        first=ids,dt=tm,reward=rew,constraint_costs=bins,columns=COMP,termination_status=['running']*(len(ids)-1)+[end],
        activated=outcome,executed_delta=motion,independent_velocity_delta=real,gate=[e['gate'] for e in rows],
        site=[e['site'] for e in rows],request=[e['request'] for e in rows],policy_version=j['hash'])
    result=dict(h_reward=float(rew.sum()),h_steps=len(rows),h_activated=sum(outcome),
       h_certified=sum(e['gate']=='certified' for e in rows),missing=missing,h_clip=np.mean(dat['alpha_clipped']),
       h_costs=dict(zip(COMP,bins.sum(0))),h_rms=np.sqrt(np.mean(np.array(motion)**2,axis=0)),
       h_time=float(tm.sum()),h_actor_us=np.median(dat['actor_us']),h_code=end)
    if ok:
        result['quality']=gates.compare(s['phases'],b)
        result['return_gain']=100*(1-s['phases']['RETURN']['fmean']/b['RETURN']['fmean'])
    return result
def execute_h(queue,n):
    import mujoco,scipy
    j=read(queue)[n]
    assert j['arm']=='H'
    if j['split']!='test':assert not (P/'protocol/frozen.json').exists()
    dest=R/n;dest.mkdir()
    start=time.time()
    cfg,_=setup(j)
    bl.instrument()
    hook=Learned(j)
    store=Storage()
    create(dest/'start.json',dict(job=j,epoch=start,cmd=sys.argv,seed=0,case=cfg['qualification_case'],
        queue_hash=sha(queue),source=stamp(),python=sys.version,numpy=np.__version__,mujoco=mujoco.__version__,
        scipy=scipy.__version__,runtime=sha(rt.__file__),affinity=list(os.sched_getaffinity(0)),pid=os.getpid()))
    with tempfile.TemporaryDirectory(prefix='bl2nh_') as folder:
        tmp=Path(folder);out=tmp/'runs'/n;out.mkdir(parents=True);(tmp/'scores').mkdir()
        hook.install(out,cfg['runtime_capture'])
        ts=time.monotonic()
        try:
            obj=rt.run_executed_case(out/'native',**cfg)
            result=dict(status=obj['status'],abort=obj.get('abort_reason'),task=obj.get('task'))
        except BaseException:
            result=dict(status='EXCEPTION',error=traceback.format_exc())
        result['wall']=time.monotonic()-ts
        dump(out/'result.json',result)
        lock=(P/'logs'/('seal'+str(int(os.environ['CPU'])//2%2)+'.lock')).open('a')
        fcntl.flock(lock,fcntl.LOCK_EX)
        try:
            hook.finish(result)
            s,raw=store.audit(tmp,out,hook.events)
            archive(out,raw)
            shutil.copytree(out,dest,dirs_exist_ok=True)
            for file in (tmp/'scores').iterdir():shutil.copy2(file,S/file.name)
            if result['status']=='EXCEPTION':raise RuntimeError(result['error'])
            m={k:s[k] for k in ('status','verified','hashes','phases','timing','counts','reason','dwell','execution_failure','protection') if k in s}
            m.update(reduce(j,n,raw,s,hook))
            m.update(wall=time.time()-start,dense=True,peak_rss_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)
            create(dest/'metrics.pending',m)
            (dest/'metrics.pending').rename(dest/'metrics.json')
            print(n,m['verified'],m.get('h_steps'),m.get('h_activated'),m.get('missing'),m['wall'])
        except BaseException:
            (dest/'error.txt').write_text(traceback.format_exc())
            if store.payload and not (out/'native/runtime_artifacts.json.gz').exists():
                archive(out,rt._jsonable(store.payload))
            shutil.copytree(out,dest,dirs_exist_ok=True)
            raise
if __name__=='__main__':execute_h(Path(sys.argv[1]),sys.argv[2])
