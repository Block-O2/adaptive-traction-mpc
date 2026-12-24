"""Full-length conditional signal experiment and separate original-age adjudication.
The diagnostic proposal recursion can continue past vetoes. It never inherits clearance."""
from handoff import *
from time_adapter import NewTaskClock,reference_transition
from traction_mpc_stage5.task import GoalTaskState
from collections import Counter
class Task:
 def __init__(self):
  self.clock=NewTaskClock(projected_dwell=True)
  self.st=GoalTaskState(phase=OUT,start_validated=True,phase_elapsed_s=0.,hold_elapsed_s=0.,outbound_hold_completed=False)
  self.evidence=None;self.prev=None;self.last=None;self.rows=[]
 def read(self,f,p):
  z=f.obs.as_array();dt=0 if self.prev is None else f.t-self.prev;self.prev=f.t
  a=dict(sample_time_s=f.t,estimated_state=z,model_version=str(belief.sequence),human_motion_valid=True,motion_source_sample_s=f.t,
   fast_motion_valid=True,fast_motion_acceleration_rad_s2=f.fast,human_motion_acceleration_rad_s2=f.slow)
  prop=self.clock.transition(spec,self.st,z[:2],z[2:],dt,sample_time_s=f.t,captured_samples=[a],physical_time_s=f.t,
         ddq_rad_s2=f.slow,acceleration_authority_valid=True,abort_reason=None)
  # Exact terminal receipt in this proposal recursion, never the future D5 task label.
  # Validate the completed interval against ITS execution lease, before the next
  # start can hide the prior 50 ms stationary endpoint.
  prev=self.last[0] if self.last is not None else p
  endpoint=prev.x(f.k)
  ready=(self.last is not None and self.last[1]+1==f.k and
    (f.k-prev.begin)*.005>=prev.s.duration_s-1e-12 and np.array_equal(self.last[2][:2],jet(endpoint)[:2]) and
    np.array_equal(self.last[3][2],endpoint.ddq_rad_s2) and not np.any(jet(endpoint)[1:]) and
    rt.in_original_terminal_box(spec,endpoint.q_rad,spec.start_return_target_rad if self.st.phase is RET else go))
  projection=None
  if prop.phase==TP.COMPLETE:
   projection=rt.causal_return_projection(spec,z,f.fast,f.slow,fast_valid=True,slow_valid=True,aligned=True,source_age_s=0.,horizon_s=.010)['ready']
   ready=ready and projection
  out=reference_transition(spec,self.st,prop,dt,ready,continuous_hold=True)
  self.st=out
  if out.phase!=p.phase and self.evidence is None:self.evidence=f.k
  if out.phase==p.phase:self.evidence=None
  self.rows.append(dict(k=f.k,phase=p.phase.value,clock=out.phase.value,ready=int(ready),dwell=out.hold_elapsed_s,evidence=self.evidence,projection=projection))
  return out.phase
def rest_until(t):
 d=(t-clock())/1e9
 if d>0:time.sleep(d)
def replay(lead,limit=N):
 tag=f'L{lead*5}'+('b' if 'reverse' in sys.argv else '')
 proc=Process(tag)
 rows=[];plans=[];branches={};events=[];samples=[];jobs=[];hist=[]
 try:
  F=frames()
  fb=Feedback();p=entry(F[0]);task=Task();counter=None
  # Historical input projection. Only sensor data enters; historical tau is absent.
  cur=fb.calc(F[0],p.s.candidate,jet(p.x(0)))
  src=0;srcjet=jet(p.x(0));srcid=p.lease.request
  g=Gate(p);prefix=True;job=None
  for k in range(limit+1):
   if job and k>job.f.k and not job.plan:
    due=job.release+(k-job.f.k)*H
    receive(proc,job,max(0,(due-clock())*1e-9))
   if job and k>job.f.k:rest_until(job.release+(k-job.f.k)*H)
   if job and job.b==k+1:
    # Barrier allowed only in the diagnostic pass. Never count late packets as timely.
    if not receive(proc,job,5.):raise TimeoutError('NO_RESULT')
    assert job.plan is not None
   release=clock();f=F[k]
   phase=task.read(f,p)
   if phase==TP.ABORTED:raise RuntimeError(str(task.st))
   if k==limit or phase==TP.COMPLETE:break
   if k%10==10-lead:
    assert job is None
    proc.counter+=1
    u=mark()
    job=make_job(proc.counter,p,f,k+lead,phase)
    job.build=u;job.release=release;job.evidence=task.evidence
    begin(proc,job)
   cross=job is not None and job.b==k+1
   j=job if cross else None
   q=j.plan if j else p
   if k in (0,1) or cross or (k-1)%10==0 or k%10==0:branches[k]=(p,j,q,cur,src,srcjet)
   a=mark();ref=jet(p.x(k))
   ctx=context(f,p)
   b=mark();c=fb.calc(f,p.s.candidate,ref);d=mark()
   y,z=pred.fused((f.current(),fb.pre,cur,c));e=mark()
   ready=(not cross or p.phase is q.phase or (j.evidence is not None and j.evidence<=j.f.k and phase is q.phase))
   code=bridge_check(j,p,q,k,ready)
   age=check_age(p,q,k)
   nxt=jet(q.x(k+1))
   # Empirical estimate, not an end-of-interval bound. Actual observation checked one frame later.
   dyn=not cross or reserve(y.v,y.a,nxt)
   # Phase mismatch veto is never resolved by applying an old TRACK.
   if phase is not q.phase:code='PHASE_LAG'
   safe=ctx and dyn and code=='OK'
   if cross:
    assert q.packet.source==j.f.t and j.f.k<k and j.z['token']['fork']==step(k+1)
   h=mark()
   # Once the actual evidence chain fails, use only single-opportunity fixtures.
   current_gate=g if prefix else Gate(p)
   mode=transaction(current_gate,p,q,j,f,cur,c,ref,safe,ready)
   m=mark()
   if mode!='TRACK':prefix=False
   reason=code if code!='OK' else 'CONTEXT' if not ctx else 'RESERVE' if not dyn else age
   assert (mode=='TRACK')==(reason=='OK'),(k,reason,mode)
   if cross:
    r=q.row
    pr=dict(k=k+1,phase=q.phase.value,old=p.phase.value,source=j.f.k,idx=j.idx,mode=q.kind,origin=q.origin,digest=q.s.digest,
     olddigest=p.s.digest,first_effect=None,first_delta=None,first_difference=None,largest_delta=0.,
     cut_ok=j.done[0]<=j.release+(lead-1)*H,bridge=code,reason=reason,chain=prefix,
     current_ok=None,since=(k+1-q.origin)*5,transition=p.phase is not q.phase,phase_evidence=j.evidence,
     join=float(np.max(abs(jet(p.x(k+1))-nxt))),**timers(j))
    plans.append(pr);jobs.append(j)
    events.append(dict(z=j.z,request=j.idx,response=q.row,schedule=bridge.encode(q.s),input_at=j.f.k))
   if k==p.begin and plans:
    pr0=plans[-1]
    if pr0['k']==k:
     assert p.row['request_id']==pr0['idx'] and jobs[-1].z['token']['fork_s']==f.t
     pr0['current_ok']=bool(ctx and reserve(f.obs.as_array()[2:],f.slow,ref))
   if counter is not None and counter[1]['first_effect'] is None:
    past,metric=counter
    # No second optimizer. Same sensor, predecessor and command history; diagnostic only.
    alt=jet(past.x(k))
    if not np.array_equal(ref[:2],alt[:2]) or k<=p.begin+1:
     keep=fb.sup;fb.sup=copy.copy(keep)
     try:other=fb.calc(f,past.s.candidate,alt)
     finally:fb.sup=keep
     diff=float(max(abs(other.tau-c.tau)))
     metric['largest_delta']=max(metric['largest_delta'],diff)
     if diff and metric['first_difference'] is None:metric['first_difference']=k+1
     # Require a nonidentical new reference beyond the seam, no use of rounding noise at F.
     if k>p.begin and not np.array_equal(ref[:2],alt[:2]) and diff and k+1<limit:
      metric.update(first_effect=k+1,first_delta=diff)
   rows.append(dict(k=k,target=k+1,phase=p.phase.value,source=src,actual_from=srcid,owner=p.lease.request,
     control_source_capture=F[src].capture,receipt_parent=current_gate.last.parent,receipt_target_step=current_gate.last.step,
     task=phase.value,pred_reserve=dyn,context_valid=ctx,
     target_owner=q.lease.request,review=p.source,origin=p.origin,transition=q.phase.value if cross else '',mode=mode,
     reason=reason,chain=prefix,owner_source=f.capture,launch=release,ready=e[0],end=m[0],minimum=float(min(z.gap)),
     **{s+'_'+n:v for s,l,r in [('context',a,b),('feedback',b,d),('predict',d,e),('check',e,h),('slot',h,m),('all',a,m)] for n,v in span(l,r).items()}))
   hist.append(np.concatenate((ref.ravel(),vec(cur),vec(c),y.a,z.a)))
   samples.append((p.lease.request,f.k,src,ref,srcjet))
   task.last=(p,k,srcjet,ref)
   fb.h.reference_motion_history.validate_at_apply(srcjet[0],srcjet[1],spec.task_joint_acceleration_limit_rad_s2)
   fb.commit(cur,F[src].t,f.t,srcjet)
   src=k;srcjet=ref;srcid=p.lease.request;cur=c
   if cross:
    counter=(p,pr) if q.kind=='new' else None
    if p.phase is not q.phase:task.evidence=None
    close_job(proc,j);job=None;p=q
   if k%500==0:print(tag,k,phase,p.kind)
  if job:
   save(proc.path/'cancel.json',dict(source=job.f.k,request=job.idx,target=job.b,rest=job.rest,clock=k,
     ready=job.plan is not None,reason='END_OF_DATA' if k==limit else 'TASK_EXIT'))
   close_job(proc,job)
 finally:
  proc.close()
  if rows:
   put(proc.path/'fast.csv',rows);put(proc.path/'task.csv',task.rows);np.save(proc.path/'values.npy',np.array(hist))
  if plans:
   put(proc.path/'plans.csv',plans)
   with gzip.open(proc.path/'jobs.pkl.gz','wb') as file:pickle.dump((jobs,branches),file,protocol=5)
   with gzip.open(proc.path/'events.jsonl.gz','wt') as file:
    for a in events:
     z=a.pop('z');a.update(token=z['token'],request_state=z['input']['observed'],wrench=z['input']['wrench'],residual=z['input']['residual'],jet=jet(z['input']['x']))
     print(json.dumps(clean(a),allow_nan=False),file=file)
   print(tag,len(rows),len(plans),Counter((v['phase'],v['mode']) for v in plans),Counter(v['reason'] for v in rows),task.rows[-1])
if __name__=='__main__':
 for t in ([6,9] if 'reverse' in sys.argv else [int(sys.argv[1])] if len(sys.argv)>1 else [9,6]):replay(t,int(sys.argv[2]) if len(sys.argv)>2 else N)
