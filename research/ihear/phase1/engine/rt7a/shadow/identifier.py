"""HI3-B research estimator. No plant, phase, file reader, history model or actuator API.
At most one pending validation. Fit shadow QPs continue while that proposal is locked."""
from collections import defaultdict
from time import perf_counter_ns as now
import numpy as np
from mechanics import DT,H0,B0,SCALE,margin
from observer import Observer
from integral import History,geometry,samples,radial,row
from qp import Config,initial,Problem,bias_test,drift_test,REF

class Identifier:
    def __init__(self,cfg=Config(),stiffness=1.,capacity=6001):
        if cfg.n not in (20,40) or cfg.hz not in (50,200):raise ValueError('sampling')
        self.cfg=cfg
        self.observer=Observer(stiffness)
        self.hist=History(cfg.n,200//cfg.hz,capacity)
        self.active=initial(cfg)
        self.problem=Problem(cfg,H0,self.active)
        self.pending=None
        self.last_proposed=-1000
        self.events=[]
        self.geometries=[]
        self.times=defaultdict(list)
        self.solves=self.errors=self.hits=0
        self.maxkkt=0.
        self.t0=None
        self.blocked=False
        self.latest=None
        self.diag=None
        self.versions=[(-1,self.active)]

    def elapsed(self,what,t):
        self.times[what].append(now()-t)

    def step(self,t,robot,wrench):
        start=now()
        if self.blocked:raise RuntimeError('stream invalid, restart required')
        if self.t0 is None:self.t0=t
        if not np.isfinite(t) or abs(t-self.t0-(self.hist.last+1)*DT)>1e-7:
            self.blocked=True
            self.pending=None
            raise ValueError('discontinuous clock')
        try:
            o=self.observer.push(robot,wrench)
        except ValueError:
            self.blocked=True
            self.pending=None
            raise
        self.elapsed('observer',start)
        result=self.consume(o)
        self.elapsed('total',start)
        return result

    def propose_geometry(self):
        h=self.hist
        t=now()
        x,r,s=geometry(h.observations[8:h.last+1:2],h.H)
        trial=x.copy()
        valid=r<.00035 and s[1]>.004
        # Trust region and feasibility include the change in the conditional prior.
        if valid:
            origin=self.active.H
            for _ in range(10):
                if np.linalg.norm(x-origin)<=.018:
                    trial_problem=Problem(self.cfg,x,self.active)
                    if trial_problem.b.min()>=-1e-10:break
                x=(x+origin)/2
            else:valid=False
        change=valid and np.linalg.norm(x-h.H)>.000025
        self.elapsed('geometry',t)
        if change:
            t=now()
            h.rebuild(x)
            self.problem=trial_problem
            self.elapsed('rebuild',t)
        self.geometries.append((h.last,h.version,r,s[0],s[-1],*trial,*h.H))

    def nominate(self,m):
        h=self.hist
        if h.last-self.last_proposed<40 or h.last<64:return
        t=now()
        self.last_proposed=h.last
        try:
            rms,bias=bias_test(h,self.problem.center)
            alt=drift_test(h,self.problem.center)
            radial0=1000*np.sqrt(np.mean(radial(h.observations[8:h.last+1:2],H0)**2))
        except (ValueError,np.linalg.LinAlgError):
            self.errors+=1
            self.elapsed('nomination',t)
            return
        self.pending=(m,self.active,rms,bias,self.diag,alt,radial0)
        self.elapsed('nomination',t)

    def assess(self,pending):
        m,a,compatible,bias,diag,alt,radial0=pending
        h=self.hist
        assert a is self.active and h.last==m.fit+122
        i=m.fit+41
        # Leave 40 whole intervening frames, then 2 independent-in-index
        # 41-frame validation blocks. Observer memory remains causal/continuous.
        obs=h.observations[i:i+82]
        def score(model):
            buf=samples(obs,model.H)
            r=np.stack([row(buf[:41],40,model.H[2]),row(buf[41:],40,model.H[2])])
            e=np.linalg.norm(r[:,:,:10]@model.theta-r[:,:,13],axis=1)
            return e,np.linalg.norm(e)/np.sqrt(2),1000*np.sqrt(np.mean(radial(obs,model.H)**2))
        e0,old,g0=score(a)
        e1,new,g1=score(m)
        step=np.max(abs((m.beta-a.beta)/SCALE))
        jump=np.max(abs(REF@(m.beta-a.beta)))
        geom=np.linalg.norm(m.H-a.H)*1000
        diff=old-new
        ok=margin(m.beta)>=.03-1e-9
        if not ok:why='mass'
        elif self.cfg.nuisance and compatible<.065 and np.linalg.norm(m.H-H0)<.0015:why='offset_or_prior'
        elif self.cfg.nuisance and self.cfg.robust and radial0<.24 and alt<.095:why='drift_or_prior'
        elif g1>max(.22,g0+.08):why='circle'
        elif not self.cfg.gate:why='accept'
        elif diff<max(.009,.025*old):why='small_gain'
        elif (e1-e0).max()>.002:why='inconsistent'
        elif jump>max(.30,6*diff) and geom<.5:why='extrapolation'
        else:why='accept'
        return dict(fit=m.fit,val_start=i,val2=i+41,decision=h.last,reason=why,
          source_version=m.version,prev=a.fit,old=old,new=new,b1_gain=e0[0]-e1[0],b2_gain=e0[1]-e1[1],
          circle_old=g0,circle_new=g1,compatible=compatible,fx=bias[0],fz=bias[1],my=bias[2],
          step=step,jump=jump,change_mm=geom,margin=margin(m.beta),rank=diag[2],drift=alt,radial0=radial0,
          smin=diag[3],smax=diag[4],faces=diag[0],kkt=diag[1],proposal=m)

    def validate(self):
        self.commit(self.assess(self.pending))

    def commit(self,event):
        m=event['proposal']
        h=self.hist
        self.pending=None
        if event['reason']=='accept':
            # Do not refit after seeing the validation blocks.
            self.active=m
            self.versions.append((h.last,m))
            self.problem=Problem(self.cfg,h.H,m)
            # A delayed proposal may refer to a previous working geometry.
            if self.problem.b.min() < -1e-9:
                t=now()
                h.rebuild(m.H)
                self.problem=Problem(self.cfg,m.H,m)
                self.elapsed('resync',t)
        self.events.append(event)

    def consume(self,o):
        """Internal causal post-observer route, also used for paired replays."""
        start=now()
        h=self.hist
        if h.last+1>=len(h.cache):raise OverflowError('end of configured episode')
        due=h.push(o)
        self.elapsed('statistics',start)
        if self.cfg.geom and h.last>=60 and (h.last-60)%80==0:
            self.propose_geometry()
        if self.pending and h.last==self.pending[0].fit+122:
            t=now()
            self.validate()
            self.elapsed('validation',t)
        if due:
            t=now()
            try:
                self.latest,self.diag=self.problem.fit(h)
                self.solves+=1
                self.hits+=int(self.diag[0]>0)
                self.maxkkt=max(self.maxkkt,self.diag[1])
            except (ValueError,np.linalg.LinAlgError):
                self.errors+=1
                self.latest=None
            self.elapsed('fit',t)
            if not self.pending and self.latest is not None:
                self.nominate(self.latest)
        self.elapsed('learning',start)
        return self.active
