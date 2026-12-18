"""Whole shadow stream. One worker and one memory-only transaction per independent arm.
Every causal state is owned by the arm. Non-timed observations are used only after the call."""
from speed import *
from revised import *
from bench import split_update
import backup,random,csv
from dataclasses import replace
from types import SimpleNamespace as Box
from time import monotonic_ns as now
def initial():
    obs=InterfaceAwareHumanStateObserver()
    obs._last=revive(q0['observer']['_last'])
    m=rt.SplitAccelerationMonitorV1()
    m._history=[revive(v) for v in q0['monitor']['_history']]
    m._latest=revive(q0['monitor']['_latest'])
    return obs,m,rt.HumanMotionAccelerationAuthorityV1(spec.task_joint_acceleration_limit_rad_s2)
class Shadow:
    def __init__(self,p,f):
        self.fb=Feedback();self.bk=backup.Backup()
        self.obs,self.mon,self.auth=initial()
        self.t=study.Task()
        self.sj=jet(p.x(0))
        self.cur=self.fb.calc(f,p.s.candidate,self.sj)
        self.g=Lean(p);self.prev=None;self.stamp=f.t
    def compute(self,m,p,j,first,launch_fn=None,detail=True):
        measured=mark if detail else nop
        a=mark()
        begin_frame()
        k=m.k
        o,it=self.obs.update(m.meas,mo,human_model_version='belief_351')
        b=measured()
        split=split_update(self.mon,o,it,self.fb.pre)
        verdict=self.auth.evaluate(split)
        if verdict.violation or not split.fast_motion_valid or not split.human_motion_valid:raise ValueError('MOTION_AUTHORITY')
        f=lab.Frame(k,o,it,m.meas,split.fast_motion_acceleration_rad_s2,split.human_motion_acceleration_rad_s2,m.capture)
        c=measured()
        phase=self.t.read(f,p)
        if phase in (TP.ABORTED,TP.COMPLETE):raise ValueError('TASK')
        d=measured()
        if launch_fn:launch_fn(f,phase,self.t.evidence,a)
        e=measured() if launch_fn else d
        q=j.plan if j else p
        ref,s=self.g.open(f,self.cur,j,k,self.prev)
        l=measured()
        tau=self.bk.prepare((f.meas,f.meas,f.t,200,60),s)
        h=measured()
        ctx=context(f,p)
        i=measured()
        cmd=self.fb.calc(f,p.s.candidate,ref)
        z=measured()
        y,w=pred.fused((f.current(),self.fb.pre,self.cur,cmd))
        u=measured()
        dyn=not j or reserve(y.v,y.a,j.nxt)
        shared=phase is not q.phase and j is None and overlap(p,f,phase,self.t.evidence,ref)
        valid=shared or phase is q.phase
        v=measured()
        # No extra end-of-data interval. Still compute and discard the candidate and STOP work.
        mode=finish(self.g,p,q,j,s,cmd,ctx and dyn,valid,tau) if k<N-1 else 'DISCARD'
        sl=measured()
        real_check=k!=p.begin or not k or (ctx and reserve(o.as_array()[2:],f.slow,ref))
        if not real_check:raise ValueError('ACTUAL_VETO')
        if self.bk.resolve(self.g):raise ValueError('UNEXPECTED_STOP')
        self.t.last=(p,k,self.sj,ref)
        self.fb.h.reference_motion_history.validate_at_apply(self.sj[0],self.sj[1],spec.task_joint_acceleration_limit_rad_s2)
        self.fb.commit(self.cur,self.stamp,f.t,self.sj)
        self.sj=ref;self.prev=f;self.stamp=f.t;self.cur=cmd
        if j and p.phase is not q.phase:self.t.evidence=None
        end_frame()
        end=mark()
        if mode!=('TRACK' if k<N-1 else 'DISCARD'):raise ValueError(mode)
        ev=Box(f=f,phase=phase,s=s,ref=ref,cmd=cmd,y=y,w=w,stop=tau,split=split,verdict=verdict,
          q=q,shared=shared,mode=mode,ctx=ctx,dyn=dyn,valid=valid,real_check=real_check)
        return ev,(a,b,c,d,e,l,h,i,z,u,v,sl,end)
def nop():return None
labels=['observer','split','task','upper','source','backup','context','feedback','predict','admit','slot','post']
def clockrow(ms):
    a=np.asarray(ms,dtype=np.int64)
    spans=np.diff(a,axis=0)
    total=a[-1]-a[0];service=total-spans[3]
    row={}
    for i,key1 in enumerate(['wall','cpu','wait']):
        row[key1]=int(service[i]);row['direct_'+key1]=int(total[i])
        for j,label in enumerate(labels):row[label+'_'+key1]=int(spans[j,i])
        row['candidate_'+key1]=int(a[10,i]-a[0,i])
        row['transaction_'+key1]=int(a[11,i]-a[0,i])
    row.update(vol=total[3],invol=total[4],faults=total[5],release=a[0,0],end=a[-1,0])
    return row
def verify_output(ev,g,t,k,truth,data):
    old=truth[k];f=ev.f
    assert f.t==old.t and np.array_equal(f.obs.as_array(),old.obs.as_array()) and np.array_equal(f.fast,old.fast) and np.array_equal(f.slow,old.slow),(k,f.fast,old.fast,f.slow,old.slow)
    result=np.concatenate((ev.ref.ravel(),vec(g.fb.pre),vec(ev.cmd),ev.y.a,ev.w.a))
    assert np.array_equal(result,data[k]),(k,result-data[k])
    assert t['clock']==ev.phase.value and float(t['dwell'])==g.t.rows[-1]['dwell']
    assert ev.ctx and ev.dyn and ev.valid and ev.real_check
    if k<N-1:
        tick=g.g.last
        assert tick is g.g.ticket and tick.src is ev.s and tick.step==step(k+1) and tick.parent==2011+k and tick.tau==tuple(ev.cmd.tau)
    return result

class Upper:
    def __init__(self,proc,p):
        self.proc=proc;self.job=None;self.p=p;self.closed=[]
    def submit(self,f,phase,evidence,a):
        # Only this operation may create a new request. All input comes from the current estimate.
        if self.job:
            old=self.job
            if not (old.rest and old.plan and old.phase is OUT and phase is HOLD and evidence==f.k):raise ValueError('STALE_PHASE')
            b=old.b
            self.closed.append(dict(source=old.f.k,idx=old.idx,b=old.b,k=f.k,why='PHASE_CHANGED',done=old.done[0]))
            close_job(self.proc,old)
        else:b=f.k+9
        self.job=launch(self.proc,self.p,f,b,phase,evidence,a[0])
        if self.job.plan:qualify(self.job)
    def poll(self,k,pace):
        j=self.job
        if not j:return None,0,0
        due=j.release+(k-j.f.k)*H
        begin=now();work=0
        if j.plan is None:
            if receive(self.proc,j,max(0,(due-now())*1e-9) if pace else 0.):
                qualify(j)
                work=now()-j.rx[0]
        if pace:study.rest_until(due)
        if j.b==k+1 and not j.plan:
            if not receive(self.proc,j,5.):raise TimeoutError('WORKER')
            qualify(j);work=now()-j.rx[0]
        return j if j.b==k+1 else None,now()-begin,work
    def advance(self,j):
        close_job(self.proc,j)
        self.job=None;self.p=j.plan
def load_inputs():
    src=Path('../BAT-3C.5/raw/V2L45')
    return (frames(),np.load(src/'values.npy'),list(csv.DictReader(open(src/'task.csv'))),
           list(csv.DictReader(open(src/'plans.csv'))),list(csv.DictReader(open(src/'fast.csv'))))
def run(tag,arms=(0,),limit=N,seed=351,hook=None,pace=False,postpone=False,warm=0):
    enable(0)
    t0=now()
    F,V,T,P,A=load_inputs()
    proc=Process(tag)
    main=next(i for i in map(int,os.environ['CPU_PAIR'].split(',')) if i!=proc.env['worker_cpu'])
    os.sched_setaffinity(0,{main})
    rng=random.Random(seed)
    path=proc.path
    rows=[];plans=[];outputs=[];tape=[]
    try:
        p=entry(F[0]);up=Upper(proc,p)
        if warm:
            for arm in arms:
                enable(arm);w=Shadow(p,F[0])
                for i in range(9):w.compute(F[i],p,None,True)
            enable(0)
        states={i:Shadow(p,F[0]) for i in arms}
        print('init monitor',len(states[arms[0]].mon._history),states[arms[0]].mon._history[-1].timestamp_s,'start',F[0].t)
        # Discard warm-up state and arithmetic caches. Keep genuinely recurring work.
        digests.clear();bat6.counts(False)
        if hook:hook.setup()
        launch0=now()
        for k,m in enumerate(F[:limit]):
            p=up.p
            j,waiting,recv=up.poll(k,pace)
            order=rng.sample(arms,len(arms))
            if hook:order=list(arms)
            frame=[];vals=[]
            for ix,arm in enumerate(order):
                enable(arm)
                g=states[arm]
                if hook:hook.before(k,arm,g)
                # Do not assume a future phase change. At a pending static proposal
                # recheck the task result, then cancel and reissue only on evidence.
                need=ix==0 and (k%10==1 or (up.job is not None and up.job.rest and up.job.phase is OUT and not j))
                after=[]
                def request(f,ph,evidence,a):
                    if up.job is not None and up.job.phase is ph:return
                    if postpone and up.job is not None:after.append((f,ph,evidence,a))
                    else:up.submit(f,ph,evidence,a)
                ev,ms=g.compute(m,p,j,ix==0,request if need else None)
                cost=clockrow(ms)
                delay=0
                if after:
                    # Isolated order experiment. Retain the same sample/release and deadline.
                    start=now();up.submit(*after[0]);delay=now()-start
                if hook:hook.after(k,arm,g,ev)
                val=verify_output(ev,g,T[k],k,F,V)
                if ix==0:outputs.append(val)
                assert ev.q.lease.request==int(A[k]['target_owner']) and p.lease.request==int(A[k]['owner'])
                assert ev.shared==(A[k]['shared']=='True')
                assert j is None or j.base is p and j.plan is ev.q
                if j:
                    assert ev.q.s.digest==P[len(plans)]['digest'] and j.f.k==int(P[len(plans)]['source'])
                cut=not j or j.done[0]<=j.release+(k-j.f.k)*H
                row=dict(k=k,target=k+1,arm=arm,ix=ix,phase=ev.phase.value,owner=p.lease.request,
                  receiving=ev.q.lease.request,kind=ev.q.kind if j else 'ordinary',edge=int(bool(j)),shared=int(ev.shared),
                  changing=int(ev.phase is not p.phase or j is not None and p.phase is not ev.q.phase),
                  mode=ev.mode,cut=int(cut),wait_poll=waiting if not ix else 0,receive_work=recv if not ix else 0,
                  after=delay,offset=ms[0][0]-launch0-k*H,**cost)
                rows.append(row);frame.append(row)
                if len(arms)==1:tape.append((k,ev.phase.value,float(g.t.rows[-1]['dwell']),ev.s.parent,ev.s.step,ev.q.s.digest))
            enable(0)
            if j:
                q=j.plan
                plans.append(dict(k=k+1,source=j.f.k,idx=j.idx,kind=q.kind,phase=q.phase.value,
                    transition=int(q.phase is not p.phase),digest=q.s.digest,root=q.origin,reused=int(j.reused),
                    cut=int(cut),**timers(j)))
                up.advance(j)
            if k%500==0:print(tag,k,ev.phase,stats)
        if up.job:
            up.closed.append(dict(k=limit,idx=up.job.idx,b=up.job.b,why='END_OF_DATA'))
            close_job(proc,up.job)
        if limit==N:
            assert len(plans)==238 and sum(r['kind']=='inc' for r in plans)==29 and sum(r['kind']=='rest' for r in plans)==12
            assert [r['k'] for r in plans if r['transition']]==[1140,1250]
            for g in states.values():
                # Last sensor-only task check, no final command.
                m=F[N];o,it=g.obs.update(m.meas,mo,human_model_version='belief_351')
                sp1=split_update(g.mon,o,it,g.fb.pre)
                assert not g.auth.evaluate(sp1).violation and np.array_equal(o.as_array(),m.obs.as_array())
                assert g.t.read(replace(m,obs=o,it=it,fast=sp1.fast_motion_acceleration_rad_s2,slow=sp1.human_motion_acceleration_rad_s2),up.p) is RET
        if hook:hook.finish(path)
        save(path/'run.json',dict(tag=tag,seed=seed,limit=limit,arms=arms,main=main,worker=proc.env['worker_cpu'],
            initialization=(launch0-t0)/1e6,elapsed_ms=(now()-launch0)/1e6,counts=bat6.counts(False),
            closed=up.closed,stats=dict(stats),order_change=postpone,pace=pace,receipt=tape))
        print(tag,'OK',len(rows),len(plans),sum(r['cut'] for r in plans))
    finally:
        enable(0)
        if rows:put(path/'fast.csv',rows)
        if plans:put(path/'plans.csv',plans)
        if outputs:np.save(path/'values.npy',np.array(outputs))
        proc.close()
        os.sched_setaffinity(0,set(map(int,os.environ['CPU_PAIR'].split(','))))
if __name__=='__main__':
    tag=sys.argv[1];arms=list(map(int,sys.argv[2]))
    run(tag,arms,int(sys.argv[3]),int(sys.argv[4]),pace=len(arms)==1,postpone='defer' in sys.argv,warm=1)
