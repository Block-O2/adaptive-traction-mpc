"""A local command and deterministic loaded-stop references on its nine service boundaries."""
import os
from dataclasses import dataclass,replace
from fractions import Fraction as F
from functools import cached_property,lru_cache
import numpy as np
from phase_coordinates import Phase
from exact_runtime_reference import ExactPiece,ExactPlan,ExactSchedule,derivative,eval_poly,polynomial_in_bounds
from interval_certificate import bounds,geometry,interval,I
from native_integration import model_key
from force import wrench_batch
from profiling import meter
from math import ceil,comb
from period44 import DT,H
ONE=Phase(np.zeros(2),np.ones(2))
class Denied(ValueError):pass
class LocalSchedule(ExactSchedule):
    @cached_property
    def digest(self):return super().digest
def schedule(pieces,candidate):
    return LocalSchedule(ExactPlan(tuple(pieces)),ONE,candidate,version='pilot4_local_v1',endpoint_native_steps=sum(round(p.duration/.00025) for p in pieces))
def piece(t,rows):
    return ExactPiece(float(t),tuple(tuple(c) for c in rows),F(float(t)))
def jerk_piece(x,j,t=H):
    h=F(t);return piece(h,[(F(q),F(v)*h,F(a)*h*h/2,F(k)*h**3/6) for q,v,a,k in zip(x.q_rad,x.dq_rad_s,x.ddq_rad_s2,j)])
def brake(x,lim,cand):
    if all(x.dq_rad_s==0) and all(x.ddq_rad_s2==0):return schedule([piece(DT,[(F(q),) for q in x.q_rad])],cand)
    b=F(.035);q=[];v=[];release=[]
    for q0,v0,a0 in zip(x.q_rad,x.dq_rad_s,x.ddq_rad_s2):
        q0,v0,a0=map(F,(q0,v0,a0))
        release.append((q0,b*v0,b*b*a0/2,-b*b*a0/6))
        q.append(sum(release[-1]));v.append(v0+b*a0/2)
    n=max(1,ceil(max(float(3*abs(u)/(2*F(a))) for u,a in zip(v,lim.acceleration))/DT))
    h=F(n*DT)
    while any(3*abs(u)>2*h*F(a) for u,a in zip(v,lim.acceleration)):
        n+=1;h=F(n*DT)
    stop=piece(h,[(p,h*u,0,-h*u,h*u/2) for p,u in zip(q,v)])
    return schedule([piece(b,release),stop],cand)
@lru_cache(maxsize=8192)
def bound(c):
    return bounds(c,F(0),F(1))
def extrema(p,i,order):
    h=p.exact_duration
    co=tuple(u/h**order for u in derivative(p.coefficients[i],order))
    return co,bound(co)
def verify_motion(s,lim,sign=None):
    for p in s.plan.pieces:
        for i in range(2):
            for o,limit in [(1,lim.velocity[i]),(2,lim.acceleration[i])]:
                co,(a,b)=extrema(p,i,o); lo,hi=-F(limit),F(limit)
                if sign is not None and o==1:
                    if sign[i]>0:lo=F(0)
                    else:hi=F(0)
                if (a<lo or b>hi) and polynomial_in_bounds(co,lo,hi)['status']!='CERTIFIED':raise Denied('motion')
def qbox(p,left=F(0),right=F(1)):
    pairs=[bounds(c,left,right) if left or right!=1 else bound(c) for c in p.coefficients]
    return np.array([[np.nextafter(float(lo),-np.inf),np.nextafter(float(hi),np.inf)] for lo,hi in pairs])
def check_box(box,envelope,rom,offlo,offhi,floor):
    lo=np.nextafter(box[:,0]+offlo-8*np.spacing(np.maximum(1.,abs(box[:,0])+abs(offlo))),-np.inf)
    hi=np.nextafter(box[:,1]+offhi+8*np.spacing(np.maximum(1.,abs(box[:,1])+abs(offhi))),np.inf)
    if np.any(lo<rom[:,0]) or np.any(hi>rom[:,1]):return False
    vals=geometry([interval(a,b) for a,b in zip(lo,hi)],envelope)
    return all(v.a>=I(floor) for v in vals.values())
def certify_boxes(pieces,sch,b,offlo,offhi,floor,*,scope="both"):
    env=sch.clearance_evaluator.envelope;model=b.human_model()
    rom=np.asarray(sch.spec.q_bounds_rad).copy()
    rom[:,0]=np.maximum(rom[:,0],model.q_min_rad);rom[:,1]=np.minimum(rom[:,1],model.q_max_rad)
    boxes=np.array([qbox(p) for p in pieces])
    checks=[(np.zeros(2),np.zeros(2),floor),(offlo,offhi,0.)]
    if scope=="nominal":checks=checks[:1]
    if scope=="offset":checks=checks[1:]
    for low,high,threshold in checks:
        merged=np.stack((boxes[:,:,0].min(axis=0),boxes[:,:,1].max(axis=0)),axis=1)
        if os.getenv('P44_SPLIT_FIRST'):
            from geometry_fast44 import for_owner
            from isolated_worker import check_budget
            quick=for_owner(env,rom)
            def proved(box):
                return quick(tuple(map(float,box.flat)),low,high,threshold)
            if proved(merged):continue
            for p,box in zip(pieces,boxes):
                pending=[(F(0),F(1),0,box)]
                while pending:
                    check_budget()
                    a,z,depth,cell=pending.pop()
                    if proved(cell):continue
                    mid=(a+z)/2
                    if depth>=3:
                        if check_box(cell,env,rom,low,high,threshold):continue
                        if depth>=12 or not check_box(qbox(p,mid,mid),env,rom,low,high,threshold):
                            raise Denied('offset_geometry_or_ROM')
                    pending.extend([(a,mid,depth+1,qbox(p,a,mid)),(mid,z,depth+1,qbox(p,mid,z))])
            continue
        if check_box(merged,env,rom,low,high,threshold):continue
        for p,box in zip(pieces,boxes):
            if check_box(box,env,rom,low,high,threshold):continue
            pending=[(F(0),F(1),0)]
            while pending:
                a,z,depth=pending.pop()
                if check_box(qbox(p,a,z),env,rom,low,high,threshold):continue
                mid=(a+z)/2
                if depth>=12 or not check_box(qbox(p,mid,mid),env,rom,low,high,threshold):raise Denied('offset_geometry_or_ROM')
                pending.extend([(a,mid,depth+1),(mid,z,depth+1)])
def samples(s):
    times=np.linspace(0,s.duration_s,21);left=0.;out=np.zeros((21,3,2))
    for ix,p in enumerate(s.plan.pieces):
        right=left+p.duration
        mask=(times>=left)&((times<right) if ix<len(s.plan.pieces)-1 else True)
        u=np.clip((times[mask]-left)/p.duration,0,1)
        for i,c in enumerate(p.coefficients):
            for d in range(3):out[mask,d,i]=np.polynomial.polynomial.polyval(u,np.array(derivative(c,d),float))/p.duration**d
        left=right
    return out
def mechanics(schedules,b):
    points=np.concatenate([samples(s) for s in schedules])
    w=wrench_batch(b.human_model(),points[:,0],points[:,1],points[:,2]);m=np.linalg.norm(w[:,3:],axis=1);f=np.linalg.norm(w[:,:3],axis=1)
    if not np.isfinite(w).all() or max(f)>200+1e-9 or max(m)>60+1e-9:raise Denied('mechanics21')
    if max(f)>199.999 or max(m)>59.999:
        from traction_mpc_stage5.architecture_recovery_v2.phase3_human_waypoint import AdaptiveMechanicsScreenV22
        if not all(AdaptiveMechanicsScreenV22().evaluate(b,s.candidate,s)['feasible'] for s in schedules):raise Denied('scalar_mechanics')
@dataclass
class Packet:
    normal:object
    stops:tuple
    low:object
    high:object
    key:object
    source:float
    def in_band(self,offset):return bool(np.all(offset>=self.low) and np.all(offset<=self.high))
def certify(normal,sch,b,lim,offset,radius,sign,source):
    with meter('brake_prepare'):
        stops=tuple(brake(normal.sample(min(k*DT,normal.duration_s)),lim,normal.candidate) for k in range(1+round(normal.duration_s/DT)))
    with meter('motion'):
        verify_motion(normal,lim,sign)
        for s in stops:verify_motion(s,lim)
    schedules=(normal,*stops)
    low=offset-radius;high=offset+radius
    with meter('geometry'):
        floor=max(0.,min(sch.clearance_evaluator.evaluate(np.vstack([sch.spec.start_return_target_rad,normal.candidate.phase_goal_rad])))) if sch.preserve_task_endpoint_clearance_floor else 0.
        certify_boxes([p for s in schedules for p in s.plan.pieces],sch,b,low,high,floor)
    with meter('mechanics21'):mechanics(schedules,b)
    return Packet(normal,stops,low,high,model_key(b,sch.clearance_evaluator),source)
