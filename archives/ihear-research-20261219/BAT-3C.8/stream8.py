"""Both arms execute exactly the frozen A5 Shadow.compute with B1 planning. No writer in this process."""
from main7 import *
from time import thread_time_ns as cpu_clock
from types import SimpleNamespace as Box
import resource
def host():
    p=Path('/proc')
    return dict(t=now(),stat=(p/'stat').read_text(),load=(p/'loadavg').read_text(),
        memory=(p/'meminfo').read_text(),frequency=[line for line in (p/'cpuinfo').read_text().splitlines() if 'MHz' in line],
        pressure={k.name:k.read_text() for k in (p/'pressure').glob('*')})
def spans(i):
    a=now();b=cpu_clock()
    stamps[i]=(a,b)
def freeze_result(g):
    # These are immutable command values / per-event objects. Do not retain live controller state.
    return g.fb.pre,g.t.rows[-1]['dwell'],g.g.last,g.g.ticket
def restore_result(x):
    pre,dwell,last,ticket=x
    return Box(fb=Box(pre=pre),t=Box(rows=[dict(dwell=dwell)]),g=Box(last=last,ticket=ticket))
def controller(tag,small,feed=None):
    global stamps
    Pipeline.remote=True;Pipeline.check=False;channel.solve=dispatch
    pairs=list(map(int,os.environ['CPU_PAIR'].split(',')))
    path=Path('raw')/tag
    assert not (path/'run.json').exists()
    env=[host()];apply_arm(0)
    t0=now()
    F,V,T,P,A=service6.load_inputs()
    proc=Fixed(tag)
    os.sched_setaffinity(0,{pairs[0]})
    rng=service6.random.Random(35107+ord(tag[-2]))
    events=[];rows=[];plans=[];outputs=[];tape=[]
    def gc_callback(phase,info):events.append((now(),phase,info['generation']))
    gc.callbacks.append(gc_callback)
    stamps=[None]*(N*6)
    memo=[None]*N
    def clockrow(ms):
        return service6.clockrow(ms)
    def validate(k,ev,g,p,j):
        val=service6.verify_output(ev,g,T[k],k,F,V)
        assert ev.q.lease.request==int(A[k]['target_owner']) and p.lease.request==int(A[k]['owner'])
        assert ev.shared==(A[k]['shared']=='True')
        assert j is None or j.base is p and j.plan is ev.q
        if j:
            assert ev.q.s.digest==P[(k+1)//10-1]['digest'] and j.f.k==int(P[(k+1)//10-1]['source'])
        outputs.append(val)
    def record(k,ev,g,p,j,ms,waiting,recv,cost):
        cut=not j or j.done[0]<=j.release+(k-j.f.k)*H
        row=dict(k=k,target=k+1,arm=5,ix=0,phase=ev.phase.value,owner=p.lease.request,
            receiving=ev.q.lease.request,kind=ev.q.kind if j else 'ordinary',edge=int(bool(j)),shared=int(ev.shared),
            changing=int(ev.phase is not p.phase or j is not None and p.phase is not ev.q.phase),
            mode=ev.mode,cut=int(cut),wait_poll=waiting,receive_work=recv,after=0,offset=ms[0][0]-launch0-k*H,**cost)
        rows.append(row)
        tape.append((k,ev.phase.value,float(g.t.rows[-1]['dwell']),ev.s.parent,ev.s.step,ev.q.s.digest))
    def record_plan(k,j):
        q=j.plan
        plans.append(dict(k=k+1,source=j.f.k,idx=j.idx,kind=q.kind,phase=q.phase.value,
            transition=int(q.phase is not j.base.phase),digest=q.s.digest,root=q.origin,reused=int(j.reused),
            cut=int(j.done[0]<=j.release+(k-j.f.k)*H),**times(j)))
    try:
        p=entry(F[0]);up=Pipeline(proc,p)
        if feed and feed.early:feed.start(up,pairs)
        apply_arm(5);warm=service6.Shadow(p,F[0])
        for i in range(9):warm.compute(F[i],p,None,True)
        apply_arm(0)
        g=service6.Shadow(p,F[0])
        service6.digests.clear();service6.bat6.counts(False)
        if feed and not feed.early:
            feed.start(up,pairs)
        env.append(host())
        launch0=now()
        for k in range(N):
            i=k*6
            spans(i)
            p=up.p
            j,waiting,recv=up.poll(k,True)
            m=F[k] if feed is None else feed.take(k)
            if not small:rng.sample([5],1)
            apply_arm(5)
            need=k%10==1 or (up.job is not None and up.job.rest and up.job.phase is OUT and not j)
            def request(f,ph,evidence,a):
                if up.job is not None and up.job.phase is ph:return
                up.submit(f,ph,evidence,a)
            spans(i+1)
            ev,ms=g.compute(m,p,j,True,request if need else None)
            spans(i+2)
            if small:
                memo[k]=(ev,freeze_result(g),p,j,ms,waiting,recv)
                spans(i+3);spans(i+4)
            else:
                cost=clockrow(ms)
                spans(i+3)
                validate(k,ev,g,p,j)
                spans(i+4)
                record(k,ev,g,p,j,ms,waiting,recv,cost)
            apply_arm(0)
            if j:
                if not small:record_plan(k,j)
                up.advance(j)
            if not small and k%500==0:print(tag,k,ev.phase,service6.stats)
            spans(i+5)
        if up.job:
            up.closed.append(dict(k=N,idx=up.job.idx,b=up.job.b,why='END_OF_DATA'))
            close_job(proc,up.job)
        service6.study.rest_until(up.epoch+N*H)
        m=F[N] if feed is None else feed.take(N)
        o,it=g.obs.update(m.meas,mo,human_model_version='belief_351')
        sp1=service6.split_update(g.mon,o,it,g.fb.pre)
        assert not g.auth.evaluate(sp1).violation and np.array_equal(o.as_array(),F[N].obs.as_array())
        assert g.t.read(replace(m,obs=o,it=it,fast=sp1.fast_motion_acceleration_rad_s2,slow=sp1.human_motion_acceleration_rad_s2),up.p) is RET
        end=now();gc.callbacks.remove(gc_callback);env.append(host())
        if feed:feed.finish()
        up.finish_log()
        if small:
            for k,(ev,state,p,j,ms,waiting,recv) in enumerate(memo):
                past=restore_result(state)
                validate(k,ev,past,p,j)
                record(k,ev,past,p,j,ms,waiting,recv,clockrow(ms))
                if j:record_plan(k,j)
        assert len(plans)==238 and len(rows)==N and len(tape)==N
        assert np.array_equal(V,np.array(outputs))
        assert [list(x) for x in tape]==json.loads(Path('../BAT-3C.7/raw/gA1/run.json').read_bytes())['receipt']
        assert sum(x['kind']=='inc' for x in plans)==29 and sum(x['kind']=='rest' for x in plans)==12
        elapsed=now()
        save(path/'run.json',dict(tag=tag,main=pairs[0],worker=pairs[1],minimal=small,physics=feed is not None,
            initialization=(launch0-t0)/1e6,elapsed_ms=(end-launch0)/1e6,offline_ms=(elapsed-end)/1e6,
            closed=up.closed,stats=dict(service6.stats),receipt=tape))
        print(tag,'verified',len(rows),len(plans),end-launch0,elapsed-end)
    finally:
        if gc_callback in gc.callbacks:gc.callbacks.remove(gc_callback)
        save(path/'gc.json',events);save(path/'host.json',env)
        np.save(path/'marks.npy',np.array([x for x in stamps if x is not None],dtype=np.int64))
        if rows:put(path/'fast.csv',rows)
        if plans:put(path/'plans.csv',plans)
        if outputs:np.save(path/'values.npy',np.array(outputs))
        proc.close()
        os.sched_setaffinity(0,set(pairs))
if __name__=='__main__':controller(sys.argv[1],sys.argv[1][-1]=='1')
