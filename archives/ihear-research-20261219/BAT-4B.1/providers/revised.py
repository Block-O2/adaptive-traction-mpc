"""V2. Same worker, feedback, predictor and single shadow slot. No writer."""
from policy import *
from collections import Counter

def sample_ok(f,k,prev=None):
    return (f.k==k and f.t==f.obs.sample_timestamp_s==f.it.sample_timestamp_s
            and abs(f.t-step(k)*.00025)<1e-9 and f.capture>0
            and (prev is None or (prev.k==k-1 and prev.capture<f.capture and prev.t<f.t))
            and np.isfinite(f.fast).all() and np.isfinite(f.slow).all())

def version(p):
    # ExactPiece and coefficient tuples are frozen. Compare mutable array content too.
    s=p.s
    a=s.candidate
    arrays=(s.coordinates.start,s.coordinates.goal,p.coords.start,p.coords.goal,
            a.phase_goal_rad,a.q_waypoint_rad,a.dq_waypoint_rad_s)
    return (bind(p),p.lease,p.packet.key,p.packet.source,p.source,p.origin,p.kind,
            p.row['origin_digest'],p.row['origin_capture_ns'],p.row.get('origin_host_ns'),
            p.row.get('origin_source_s'),p.row.get('origin'),p.proof,s.version,a.phase,
            tuple((v.duration,getattr(v,'exact_duration',None),v.coefficients) for v in s.plan.pieces),
            tuple((v.shape,v.dtype.str,v.tobytes()) for v in arrays))

def environment():
    return (model_key(belief,cl),world.V.tobytes(),world.A.tobytes(),world.ROM.tobytes())

ENV=environment()

def launch(proc,p,f,b,phase,evidence,release):
    if not sample_ok(f,f.k) or f.k<=p.source or not p.valid(f.k):raise ValueError('STALE_SAMPLE')
    if phase is not p.phase and (evidence is None or evidence>f.k):raise ValueError('NO_PHASE_EVIDENCE')
    proc.counter+=1
    a=mark()
    j=make_job(proc.counter,p,f,b,phase)
    j.process=proc
    j.evidence=evidence
    j.build=a
    j.release=release
    j.reused=j.rest and p.kind=='rest' and p.phase is phase
    if not j.reused:
        begin(proc,j)
    else:
        if proc.pending is not None:raise ValueError('SECOND_REQUEST')
        if np.any(jet(j.x)[1:]) or not rt.in_original_terminal_box(spec,j.x.q_rad,
                spec.start_return_target_rad if phase is RET else go):raise ValueError('NOT_REST')
        proc.pending=j
        j.sent=mark()
        # Reuse polynomial only. Re-evaluate all five wrench samples, motion and clearance.
        vs=components(np.zeros((1,2)),x=j.x,sign=j.ph.sign,hard_accel=lim.acceleration,
          span=abs(go-spec.start_return_target_rad),model=mo,residual=j.z['input']['residual'],arm='C3')
        pkt,proof=inspect_candidate(p.s,sch,belief,lim,j.ph.sign,f.t,vs[-1][0],vs[1][0])
        r=dict(request_id=j.idx,selected='rest',digest=p.s.digest,origin_digest=p.row['origin_digest'],
            origin_capture_ns=p.row['origin_capture_ns'],source_s=f.t,checks=proof)
        j.plan=make_plan(b,f.k,p.origin,phase,j.ph,pkt,None,r)
        j.done=j.post=mark()
    return j

def qualify(j):
    if hasattr(j,'sealed_version'):raise ValueError('REPLAY')
    p,q=j.base,j.plan
    if q.phase is not j.phase or q.source!=j.f.k or q.lease.end!=step(j.b+10):
        raise ValueError('BIND')
    if q.kind!='rest':
        r=q.row
        if not (r['plan_call'] and r['mode']=='PLAN' and r['choice']['status']=='passed'
                and (r['choice']['lane']=='inc')==(q.kind=='inc')
                and r['input']['epoch']==j.z['input']['epoch_s']
                and np.array_equal(r['input']['obs'],j.z['input']['observed'])
                and np.array_equal(r['input']['w'],j.z['input']['wrench'])
                and np.max(abs(r['input']['res']-j.z['input']['residual']))<=1e-9):
            raise ValueError('DYNAMIC_EVIDENCE')
    if q.kind in ('inc','rest') and (p.origin!=q.origin or
        p.row['origin_capture_ns']!=q.row['origin_capture_ns'] or
        p.row['origin_digest']!=q.row['origin_digest']):raise ValueError('ROOT')
    # Original channel verified worker digest and exact input. Check seam once here,
    # retaining the actual receiving jet (not the parent approximation) for reserve.
    nxt=jet(q.x(j.b))
    if not (p.valid(j.b-1) and p.lease.end==step(j.b) and q.valid(j.b) and q.begin==j.b
        and q.packet.source==j.f.t and q.lease.request==j.idx>p.lease.request
        and q.lease.model==p.lease.model==key and np.max(abs(nxt-jet(j.x)))<=1e-10):
        raise ValueError('STATIC_JOIN')
    if p.phase is not q.phase and (j.evidence is None or j.evidence>j.f.k
        or np.any(nxt[1:]) or np.any(jet(j.x)[1:]) or not np.array_equal(jet(p.x(j.b-1)),jet(j.x))):
        raise ValueError('PHASE')
    j.nxt=np.frombuffer(nxt.tobytes(),dtype=nxt.dtype).reshape(3,2)
    j.seam=(j,p,q,p.s,q.s,bind(p),bind(q),j.idx,j.b,j.f,j.evidence)
    j.sealed_version=version(q)
    j.done=mark()

def overlap(p,f,phase,evidence,ref):
    # Remain inside the same lease. No postponement of the task clock or grant of motion.
    if (p.phase,phase) not in ((OUT,HOLD),(HOLD,RET)) or evidence is None or evidence>f.k:
        return False
    if not p.valid(f.k+1) or np.any(ref[1:]) or not rt.in_original_terminal_box(spec,ref[0],go):
        return False
    if p.kind!='rest' and (f.k-p.begin)*.005<p.s.duration_s:return False
    return np.array_equal(jet(p.x(f.k+1)),ref)

def allowed(j,p,q,k,phase_valid):
    if not phase_valid:return False
    if q is p:return j is None and p.valid(k+1)
    return (j is not None and j.process.pending is j and hasattr(j,'sealed_version') and j.sealed_version==version(q)
            and qualified4(j,p,q,k,phase_valid))

class Lean(Historical):
    review4=using(Gate.review4,check_age=source_age,qualified4=allowed)
    def __init__(self,p,seal=None):
        super().__init__(p)
        self.seal=version(p) if seal is None else seal
    def open(self,f,cur,j,k,prev):
        p=self.owner
        if not sample_ok(f,k,prev) or not p.valid(k) or self.seal!=version(p) or (j and j.base is not p):
            raise ValueError('SOURCE_OWNER')
        ref=jet(p.x(k))
        n=100000000000+k*H
        s=Source(step(k),2011+k,p.lease,n,n+300000,n+H,tuple(ref.ravel()),tuple(cur.tau))
        self.publish(s)
        self.request=j
        self.next=p
        self.k=k
        return ref,s
    def current(self,p,q,j):
        return (super().current(p,q,j) and version(p)==self.seal and environment()==ENV
                and (q is p or allowed(j,p,q,self.k,True)))
    def take(self,b,p,q,j):
        ok=super().take(b,p,q,j)
        if ok and self.last.branch=='TRACK' and j is not None:self.seal=j.sealed_version
        return ok

def finish(g,p,q,j,s,c,ok,phase_valid,tau=()):
    n=s.stamp
    g.put(proposal(s,c.tau,n+3500000,ok))
    tag=g.review4(q,proposal(s,tau,n+1600000),n+4500000,phase_valid,conditional=True)
    if tag not in ('TRACK','STOP'):return tag
    ticket=g.issue4(p,q,j,n+4800000)
    if not ticket or not g.ack(ticket,n+4900000) or not g.take(g.k+1,p,q,j):return 'FAILED_ACK'
    return tag

def v2(lead):
    tag='V2L'+str(lead*5)
    proc=Process(tag)
    rows=[];plans=[];history=[];cancelled=[];events=[]
    try:
        F=frames()
        fb=Feedback()
        p=entry(F[0])
        task=study.Task()
        ref=jet(p.x(0))
        cur=fb.calc(F[0],p.s.candidate,ref)
        src=0;srcjet=ref;srcid=p.lease.request
        g=Lean(p);job=None;chain=True
        for k,f in enumerate(F):
            if job:
                due=job.release+(k-job.f.k)*H
                if not job.plan and receive(proc,job,max(0,(due-clock())*1e-9)):qualify(job)
                study.rest_until(due)
                if job.b==k+1 and not job.plan:
                    # Only continue producing diagnostic fixtures. Never mask a late result.
                    if not receive(proc,job,5.):raise TimeoutError('NO_RESULT')
                    qualify(job)
            release=clock()
            phase=task.read(f,p)
            if phase==TP.ABORTED:raise ValueError('ABORT')
            if k==N or phase==TP.COMPLETE:break
            if job and phase is not job.phase:
                # Cancel a superseded static job. No automatic retry for motion or deadline failure.
                if not job.rest or phase is not HOLD or not job.plan:raise ValueError('STALE_PHASE')
                cancelled.append(dict(k=k,request=job.idx,source=job.f.k,b=job.b,reason='PHASE_CHANGED',
                                      static_ns=job.done[0],release_ns=job.release))
                b=job.b
                close_job(proc,job)
                job=launch(proc,p,f,b,phase,task.evidence,release)
                if not job.rest:raise ValueError('NO_INTERSECTION')
                qualify(job)
            elif k%10==10-lead:
                job=launch(proc,p,f,k+lead,phase,task.evidence,release)
                if job.plan:qualify(job)
            j=job if job and job.b==k+1 else None
            q=j.plan if j else p
            a=mark()
            ref,s=g.open(f,cur,j,k,F[k-1] if k else None)
            ctx=context(f,p)
            b0=mark()
            c=fb.calc(f,p.s.candidate,ref)
            d=mark()
            y,z=pred.fused((f.current(),fb.pre,cur,c))
            e=mark()
            dyn=not j or reserve(y.v,y.a,j.nxt)
            shared=phase is not q.phase and j is None and overlap(p,f,phase,task.evidence,ref)
            phase_ok=shared or phase is q.phase
            h=mark()
            # Final source may compute, but there is no complete target in this file.
            mode=finish(g,p,q,j,s,c,ctx and dyn,phase_ok) if k<N-1 else 'DISCARD'
            m=mark()
            cut=not j or j.done[0]<=j.release+(k-j.f.k)*H
            chain=chain and mode=='TRACK' and cut
            reason='OK' if mode=='TRACK' else 'PHASE_LAG' if not phase_ok else 'CONTEXT' if not ctx else 'RESERVE' if not dyn else 'GATE'
            if j:
                plans.append(dict(k=k+1,phase=q.phase.value,old=p.phase.value,source=j.f.k,idx=j.idx,mode=q.kind,origin=q.origin,
                    digest=q.s.digest,olddigest=p.s.digest,cut_ok=cut,reason=reason,chain=chain,current_ok=None,
                    since=(k+1-q.origin)*5,transition=p.phase is not q.phase,phase_evidence=j.evidence,
                    join=float(np.max(abs(jet(j.x)-j.nxt))),reused=j.reused,**timers(j)))
                events.append(dict(token=j.z['token'],request=j.idx,response=q.row,schedule=bridge.encode(q.s),input_at=j.f.k,
                    residual=j.z['input']['residual'],wrench=j.z['input']['wrench'],request_state=j.z['input']['observed'],
                    origin_capture_ns=q.row['origin_capture_ns'],jet=jet(j.x)))
            if k==p.begin and plans and plans[-1]['k']==k:
                plans[-1]['current_ok']=bool(ctx and reserve(f.obs.as_array()[2:],f.slow,ref))
                if not plans[-1]['current_ok']:raise ValueError('ACTUAL_VETO')
            if k==N-1:reason='END_OF_DATA'
            rows.append(dict(k=k,target=k+1,phase=p.phase.value,source=src,actual_from=srcid,owner=p.lease.request,
                control_source_capture=F[src].capture,receipt_parent=s.parent,receipt_target_step=s.step+20,
                task=phase.value,pred_reserve=dyn,context_valid=ctx,shared=shared,
                target_owner=q.lease.request,review=p.source,origin=p.origin,transition=q.phase.value if j else '',
                mode=mode,reason=reason,chain=chain,owner_source=f.capture,launch=release,ready=e[0],end=m[0],minimum=float(min(z.gap)),
                **{name+'_'+n:v for name,l,r in [('context',a,b0),('feedback',b0,d),('predict',d,e),('check',e,h),
                    ('slot',h,m),('all',a,m)] for n,v in span(l,r).items()}))
            history.append(np.concatenate((ref.ravel(),vec(cur),vec(c),y.a,z.a)))
            task.last=(p,k,srcjet,ref)
            fb.h.reference_motion_history.validate_at_apply(srcjet[0],srcjet[1],spec.task_joint_acceleration_limit_rad_s2)
            fb.commit(cur,F[src].t,f.t,srcjet)
            src=k;srcjet=ref;srcid=p.lease.request;cur=c
            if j:
                close_job(proc,j)
                job=None
                p=q
                if j.base.phase is not p.phase:task.evidence=None
            if not chain:g=Lean(p,j.sealed_version if j else g.seal)
            if k%500==0:print(tag,k,phase,p.kind)
        if job:
            cancelled.append(dict(k=k,b=job.b,request=job.idx,source=job.f.k,reason='END_OF_DATA'))
            close_job(proc,job)
    finally:
        proc.close()
        save(proc.path/'cancel.json',cancelled)
        if rows:
            put(proc.path/'fast.csv',rows)
            put(proc.path/'task.csv',task.rows)
            np.save(proc.path/'values.npy',np.array(history))
        if plans:
            put(proc.path/'plans.csv',plans)
            with gzip.open(proc.path/'events.jsonl.gz','wt') as out:
                for a in events:print(json.dumps(clean(a),allow_nan=False),file=out)
            print(tag,len(rows),len(plans),Counter(v['reason'] for v in rows),task.rows[-1])
