"""Shadow only. Single writer retained. A new lease is not a second active Owner."""
from upper import *
from slot import Slot,Source,Proposal,torque
def proposal(s,tau,time,safe=True):return Proposal(s,s.step+20,s.parent,tuple(tau),time,safe)
def reserve(v,a,j):
 return bool(np.all(abs(v-j[1])+base.V*sch.reference_velocity_fraction<=base.V) and
             np.all(abs(a-j[2])+base.ACC*sch.reference_acceleration_fraction<=base.ACC))
def context(f,p):
 z=f.obs.as_array()
 goal=spec.start_return_target_rad if p.phase is RET else go
 return (p.valid(f.k) and p.packet.key==model_key(belief,cl)==key and p.s.candidate.phase is p.phase and
  np.max(abs(p.s.candidate.phase_goal_rad-goal))<=1e-12 and p.packet.source<=f.t and f.t==f.obs.sample_timestamp_s==f.it.sample_timestamp_s and
  f.obs.human_model_version==('belief_'+str(belief.sequence)) and np.isfinite(z).all() and np.all(z[:2]>=base.ROM[:,0]) and np.all(z[:2]<=base.ROM[:,1]) and
  cl.evaluate(z[:2])>=0 and np.all(abs(f.meas.robot_dq_rad_s)<=rt.CR12_VELOCITY_LIMITS_RAD_S+1e-9) and
  not rt.task_limit_violation(spec,z[:2],z[2:],f.slow,acceleration_authority_valid=True))
def bridge_check(j,p,q,k,phase_ready):
 if q is p:return 'OK' if p.valid(k+1) else 'END'
 if j is None or j.plan is not q or j.base is not p or j.idx!=q.lease.request or j.b!=k+1:return 'REQUEST'
 t=j.z['token']
 if not (p.valid(k) and bind(p)==t['base'] and q.begin==k+1 and q.valid(k+1) and
        j.f.k==q.source<=k and p.lease.end==step(k+1) and q.lease.begin==step(k+1) and
        p.lease.model==q.lease.model==key and p.lease.request<q.lease.request and q.phase is j.phase and
        q.packet.source==t['source']==j.f.t and t['capture']==j.f.capture and t['fork']==step(k+1)):return 'IDENTITY'
 a,b=jet(p.x(k+1)),jet(q.x(k+1))
 if not np.max(abs(a-b))<=1e-10 or not np.array_equal(a,jet(j.x)):return 'C2'
 if p.phase is not q.phase and (not phase_ready or np.any(a[1:]) or np.any(b[1:]) or not np.array_equal(jet(p.x(k)),a)):return 'PHASE'
 if q.kind=='inc' and (q.origin!=p.origin or q.row['origin_digest']!=p.row['origin_digest']):return 'SUFFIX'
 return 'OK'
def origin_ok(p,k):
 # Test the actual original trajectory timestamp across the full half-open interval.
 return 0<=p.origin<=p.source<=k and k+1-p.origin<=20
def check_age(p,q,k):
 if (k+1-q.origin)*5>=100:return 'AGE100'
 if not origin_ok(p,k) or not origin_ok(q,k+1):return 'INTERVAL_AGE'
 return 'OK'
def preflight(j):
 # Only in this single-writer, private, no-mutation harness. Source measurements,
 # revocation and age are not cached. Store approval of a polynomial seam, no right.
 p=j.base;q=j.plan
 if getattr(j,'seam',None) is not None:raise ValueError('DOUBLE_PREFLIGHT')
 if not q or bridge_check(j,p,q,j.b-1,True)!='OK':raise ValueError('SEAM')
 j.seam=(j,p,q,p.s,q.s,bind(p),bind(q),j.idx,j.b,j.f,j.evidence)
def qualified4(j,p,q,k,phase_ready):
 if j is None or not getattr(j,'seam',None):return bridge_check(j,p,q,k,phase_ready)=='OK'
 u,x,y,xs,ys,b1,b2,num,b,source,proof=j.seam
 t=j.z['token']
 return (u is j and p is x is j.base and q is y is j.plan and p.s is xs and q.s is ys and
  b==j.b==k+1 and num==j.idx==t['request'] and j.f is source and j.evidence==proof and
  t['base']==b1==bind(p) and b2==bind(q) and t['capture']==source.capture and t['source']==source.t and
  t['fork']==step(b) and t['phase']==q.phase.value and t['key']==key and
  (p.phase is q.phase or phase_ready and proof is not None and proof<=source.k))
class Gate(Slot):
 def __init__(self,p):
  super().__init__();self.owner=p;self.request=None
 def start(self,f,actual,reference,at,pub,request):
  p=self.owner
  if (f.k*20+40200< p.lease.begin or not p.valid(f.k) or not np.array_equal(reference,jet(p.x(f.k))) or
      request is not None and request.base is not p):raise ValueError('SOURCE_OWNER')
  s=Source(step(f.k),2011+f.k,p.lease,at,pub,at+H,tuple(reference.ravel()),tuple(actual.tau))
  self.publish(s);self.request=request;self.next=p;self.k=f.k
  return s
 def review4(self,q,stop,at,qualified,*,conditional=False):
  self.own()
  if self.state!='OPEN':raise ValueError('STATE')
  s=self.src;p=self.pending;b=s.target_ns
  if s.published<s.stamp or s.published>at or not b-500000<=at<=b-200000 or not torque(s.actual) or b-s.stamp!=H:
   self.state='FAULT';return 'INVALID_OR_LATE'
  if not stop or stop.src is not s or not stop.safe or not s.published<=stop.ready<=min(b-1400000,at) or stop.step!=s.step+20 or stop.parent!=s.parent or not (torque(stop.tau) or (conditional and stop.tau==())):
   self.state='FAULT';return 'NO_RESERVE'
  if not conditional:self.state='FAULT';return 'UNPROVEN'
  ok=(not self.stop and p is not None and p.src is s and p.step==s.step+20 and p.parent==s.parent and
     s.published<=p.ready<=min(at,b-500000) and p.safe and torque(p.tau) and s.owner is self.owner.lease and
     q is not None and check_age(self.owner,q,self.k)=='OK' and
     qualified4(self.request,self.owner,q,self.k,qualified))
  self.next=q if ok else None;self.selected=p if ok else stop;self.choice='TRACK' if ok else 'STOP'
  self.sealed=(self.owner,self.next,self.request,self.src,self.selected)
  self.state='REVIEWED';return self.choice
 def current(self,p,q,j):
  return (all(a is b for a,b in zip(self.sealed,(p,q,j,self.src,self.selected))) and
      p is self.owner and self.src.owner is p.lease and q is self.next and j is self.request and
      (q is p or j is not None and j.plan is q and j.base is p and q.lease.request==j.idx==j.z['token']['request']))
 def issue4(self,p,q,j,now):
  self.own()
  if self.state!='REVIEWED':return None
  if self.choice=='TRACK' and not self.current(p,q,j):self.revoke();return None
  return self.select(p.lease,now)
 def take(self,b,p,q,j):
  self.own()
  if self.state!='CONFIRMED':return False
  if self.choice=='TRACK' and not self.current(p,q,j):self.revoke();return False
  if not self.consume(step(b),p.lease):return False
  self.owner=self.next;self.request=None
  return True
def transaction(g,p,q,j,f,cur,c,ref,safe,phase_ready,base_ns=100000000000):
 # Constructive timing witness only. No branch here can write to a plant.
 n=base_ns+f.k*H
 s=g.start(f,cur,ref,n,n+300000,j)
 g.put(proposal(s,c.tau,n+3500000,safe))
 tag=g.review4(q,proposal(s,(),n+1600000),n+4500000,phase_ready,conditional=True)
 if tag not in ('TRACK','STOP'):return tag
 r=g.issue4(p,q,j,n+4800000)
 if not r or not g.ack(r,n+4900000) or not g.take(f.k+1,p,q,j):return 'FAILED_ACK'
 return tag
