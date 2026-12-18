"""Bounded BAT search. No controller, solver, simulation or learned policy."""
from score import *
from path import Batch,assemble,suffix,motion_mask
from domain import bounds,solve_times,grid
from dataclasses import dataclass
import pickle
STAGES='input domain grid times construct motion evaluate dynamics geometry check assemble rank serialize refine total'.split()

@dataclass
class Result:
    b:object
    out:dict
    reason:np.ndarray
    lane:str
    kind:np.ndarray
    def row(self,j):
        b=self.b
        return dict(id=b.x.id,lane=self.lane,kind=self.kind[j],local=j,u0=b.U[j,0],u1=b.U[j,1],
            t0=b.T[j,0],t1=b.T[j,1],status=self.reason[j],**{k:v[j] for k,v in self.out.items()})
@dataclass
class Choice:
    group:Result
    j:int
    s:object
    lower:np.ndarray
    @property
    def J(self):return self.group.out['J'][self.j]
    def row(self):
        return dict(**self.group.row(self.j),**dict(zip(keys,self.lower)),digest=self.s.digest)

class Search:
    def __init__(self,x,contract,details):
        self.x=x;self.stats=Counter();self.counts=Counter();self.contract=contract
        self.details=details;self.groups=[];self.fail=[];self.why='ok'
        self.res=x.residual()
    def batch(self,b,lane,kind,limit):
        st=self.stats;cnt=self.counts
        out,reason=score(b,self.res,self.contract,st,cnt,self.details)
        g=Result(b,out,reason,lane,kind)
        if self.details:self.groups.append(g)
        tic=clock()
        order=np.argsort(out['J'],kind='stable')
        order=order[reason[order]=='screened']
        st['rank']+=clock()-tic
        cnt['screened']+=len(order)
        for j in order[:limit]:
            tic=clock()
            ok,lower,n=continuous(b,j)
            cnt['rechecks']+=1;cnt['check_nodes']+=n
            st['check']+=clock()-tic
            if not ok:
                reason[j]='continuous' if n else 'node_cap'
                continue
            tic=clock()
            try:s=assemble(b,j)
            except ValueError as exc:
                reason[j]=str(exc);continue
            finally:st['assemble']+=clock()-tic
            reason[j]='passed'
            return Choice(g,j,s,lower)
        reason[order[limit:]]='review_cap'
        return None
    def new(self,U,lane,limit=4):
        if not len(U):return None
        st=self.stats;cnt=self.counts
        tic=clock();T,d=solve_times(self.x,U)
        st['times']+=clock()-tic
        cnt[lane]+=len(T);cnt['attempts']+=len(T)
        tic=clock();U=np.vstack([U,U])
        kinds=np.repeat(['ind','com'],len(U)//2)
        finite=np.isfinite(T).all(1)
        use=motion_mask(self.x,U,T,d)
        if self.details:
            for j in np.where(~use)[0]:
                self.fail.append(dict(id=self.x.id,lane=lane,kind=kinds[j],u0=U[j,0],u1=U[j,1],
                        t0=T[j,0],t1=T[j,1],status='motion' if finite[j] else ('intersection' if kinds[j]=='com' else 'hull')))
        st['motion']+=clock()-tic
        cnt['timed']+=int(sum(finite));cnt['motion_ok']+=int(sum(use))
        if not use.any():return None
        tic=clock();b=Batch(self.x,U[use],T[use],d[use])
        st['construct']+=clock()-tic
        return self.batch(b,lane,kinds[use],limit)
    def old(self,s,lane):
        if s is None:return None
        tic=clock()
        b=Batch(self.x,s=s);self.counts['attempts']+=1
        self.stats['construct']+=clock()-tic
        return self.batch(b,lane,[lane],1)
    def best(self,*choices):
        tic=clock()
        c=min((z for z in choices if z is not None),key=lambda y:y.J,default=None)
        self.stats['rank']+=clock()-tic
        return c
    def rows(self):
        return self.fail+[g.row(j) for g in self.groups for j in range(len(g.reason))]

def plan(x,contract='B',details=False):
    start=clock()
    e=Search(x,contract,details)
    s,e.held_status=suffix(x)
    st=e.stats;cnt=e.counts
    st['input']=clock()-start
    tic=clock()
    box,e.why=bounds(x);e.box=box
    st['domain']+=clock()-tic
    coarse=fine=None
    if box is not None:
        tic=clock();U=grid(box)
        st['grid']+=clock()-tic
        coarse=e.new(U,'coarse')
        if coarse:
            left=clock();U=grid(box,center=coarse.group.b.U[coarse.j])
            st['grid']+=clock()-left
            fine=e.new(U,'fine')
            st['refine']+=clock()-left
    e.fresh=e.best(coarse,fine)
    e.inc=e.old(s,'inc')
    if s is not None:e.held_status='passed' if e.inc else 'rejected'
    e.chosen=e.best(e.fresh,e.inc)
    tic=clock()
    e.packet=None
    if e.chosen:
        src=x.source if e.chosen is e.inc else x.epoch
        obj=e.chosen.s
        e.packet=pickle.dumps((obj,src,x.epoch,obj.digest),protocol=5)
        cnt['bytes']=len(e.packet)
    st['serialize']+=clock()-tic
    assert cnt['attempts']<=91
    st['total']=clock()-start
    return e

def dense(x,contract,box,inc):
    """Never called from plan(). Full Cartesian product in manageable blocks."""
    e=Search(x,contract,True)
    best=None
    if box is not None:
        U=grid(box,33)
        for j in range(0,len(U),128):
            z=e.new(U[j:j+128],'dense',256)
            best=e.best(best,z)
    e.fresh=best;e.chosen=e.best(best,inc)
    return e
