"""Evaluation only. Ground truth cannot enter estimator or validator."""
from dataclasses import dataclass
import numpy as np
from mechanics import design, state, soft, jac, torque, mass, margin, rms, SCALE, B0,H0,DT
from streams import folder

rng=np.random.default_rng(590463)
x=rng.uniform(15,108,3072)
Q=np.deg2rad(np.c_[x,np.clip(x+rng.uniform(-33,24,len(x)),8,116)])
V=rng.uniform(-.7,.7,Q.shape)
GRID=design(Q,V,rng.uniform(-1.35,1.35,Q.shape))
A=np.stack(np.meshgrid([-.5,0,.5],[-.5,0,.5]),-1).reshape(-1,2)
LAM=np.array([0,.25,.5,1.,2.,4.])
PEN=LAM[:,None,None]*np.sum(A*A,axis=1)
def feature(q,v):return np.c_[np.ones(len(q)),2*q/np.deg2rad(125.)-1,v/(1+abs(v))]
GF=feature(Q,V)
@dataclass
class Estimate:
    H:np.ndarray
    beta:np.ndarray
    W:np.ndarray=None

def residual(m,f):
    return 0 if getattr(m,'W',None) is None else np.clip(f@m.W.T,-12.,12.)

def costs(m,q,v):
    J=jac(q,m.H)
    B=J.transpose(0,2,1)@(J*np.array([1.,1.,.12**2])[None,:,None])
    b=design(q,v,v*0)@m.beta-soft(q,v)+residual(m,feature(q,v))
    t=mass(q,m.beta)@A.T+b[:,:,None]
    return np.sqrt(np.sum(t*np.linalg.solve(B,t),axis=1))

def accel(q,v,w,m):
    rhs=torque(q,w,m.H)+soft(q,v)-design(q,v,v*0)@m.beta-residual(m,feature(q,v))
    return np.linalg.solve(mass(q,m.beta),rhs[:,:,None])[:,:,0]

def response(o,qref,m):
    # Conditional forced response at nonoverlapping 100 ms windows.
    idx=np.arange(0,len(o)-20,20)
    q,v,_=state(o[idx],m.H)
    for j in range(20):
        first=o[idx+j,7:]
        a=accel(q,v,first,m)
        u=v+.5*DT*a
        v+=DT*accel(q+.5*DT*v,u,.5*(first+o[idx+j+1,7:]),m)
        q+=DT*u
    return np.rad2deg(rms(q-qref[idx+20]))

def readtruth(name):
    with np.load(folder(name)/('eval_'+name+'.npz')) as z:
        return {k:z[k] for k in ('q','v','acc','H','b')}
class Score:
    def __init__(self,case,o):
        z=readtruth(case)
        self.q,self.v,self.H,self.b=z['q'],z['v'],z['H'],z['b']
        self.Y=design(self.q,self.v,z['acc'])
        self.F=feature(self.q,self.v)
        self.o=o
        with np.load(folder(case)/(case+'.npz')) as d:ph=d['phase']
        self.end=np.flatnonzero(ph=='HOLD')[0]
        self.ret=np.flatnonzero(ph=='RETURN')[0]
        self.true_cost=costs(Estimate(self.H,self.b),self.q[self.ret::4],self.v[self.ret::4])
        self.other=None
        if case.endswith('matched'):
            r=readtruth(case[:3]+'_B16')
            self.other=design(r['q'],r['v'],r['acc']),feature(r['q'],r['v'])
    def grid(self,m):
        return rms(GRID@(m.beta-self.b)+residual(m,GF))
    def predict(self,m,i):
        return rms(self.Y[i]@(m.beta-self.b)+residual(m,self.F[i]))
    def decision(self,m):
        a,b,_=state(self.o[self.ret::4],m.H)
        estimate=costs(m,a,b)
        selected=(estimate+PEN).argmin(2)
        real=self.true_cost+PEN
        regret=np.take_along_axis(real,selected[:,:,None],axis=2)[:,:,0]-real.min(2)
        gap=np.partition(real,1,axis=2)[:,:,1]-real.min(2)
        return dict(wrong_pct=100*np.mean(regret>1e-9),regret=regret.mean(),regret_max=regret.max(),
            regret95=np.quantile(regret,.95),wrong_gap01=np.sum((regret>1e-9)&(gap>.01)),
            clear_count=np.sum(gap>.01),score_mae=np.mean(abs(estimate-self.true_cost)),queries=selected.size)
    def evaluate(self,versions,full=True):
        n,r=self.end,self.ret
        ks=np.array([i for i,m in versions])
        # use last effective model at or before the final OUT sample
        before=lambda j:versions[np.searchsorted(ks,j,'right')-1][1]
        out=before(n-1)
        final=versions[-1][1]
        grid=np.array([self.grid(m) for _,m in versions])
        pos=np.searchsorted(ks,np.arange(len(self.q)),side='right')-1
        errors=grid[pos]
        gerr=lambda m:np.linalg.norm(m.H-self.H)*1e3
        tv=np.linalg.norm(np.diff(np.stack([m.beta for _,m in versions]),axis=0)/SCALE,axis=1)
        jump=[rms(GRID@(m.beta-p.beta)+residual(m,GF)-residual(p,GF)) for (_,m),(_,p) in zip(versions[1:],versions)]
        # Each evaluation frame is scored using the model available BEFORE this frame.
        curves=np.empty(len(self.q))
        for j,(k,m) in enumerate(versions):
            sl=slice(k+1,(versions[j+1][0]+1) if j+1<len(versions) else len(curves))
            curves[sl]=np.linalg.norm(self.Y[sl]@(m.beta-self.b)+residual(m,self.F[sl]),axis=1)
        better=np.flatnonzero(grid<grid[0]-.01)
        d=dict(first_s=ks[1]*DT if len(ks)>1 else None,useful_s=ks[better[0]]*DT if len(better) else None,
            prior=grid[0],grid_out=self.grid(out),grid_final=grid[-1],avg_grid=errors.mean(),peak_grid=errors.max(),
            ret=self.predict(out,slice(r,None)),hold=self.predict(out,slice(n,r)),
            online_ret=np.sqrt(np.mean(curves[r:]**2)),online_all=np.sqrt(np.mean(curves**2)),
            early_late=self.predict(before(n//3-1),slice(n//3,n)),geom_out_mm=gerr(out),geom_final_mm=gerr(final),
            mape=100*np.mean(abs(final.beta/self.b-1)),scaled=np.linalg.norm((final.beta-self.b)/SCALE),
            tv=tv.sum(),max_jump=max(jump,default=0.),bad_jumps=np.sum(np.diff(grid)>.01),updates=len(ks)-1,
            min_margin=min(margin(m.beta) for _,m in versions))
        if full:
            d.update(self.decision(out))
            d['q100_deg']=response(self.o[r:],self.q[r:],out)
            if self.other:
                Y,F=self.other
                d['B16']=rms(Y@(out.beta-self.b)+residual(out,F))
        trace=[]
        if full:
            for j in sorted(set([*range(0,len(self.q),40),n-1,r-1,len(self.q)-1])):
                m=versions[pos[j]][1]
                trace.append(dict(t=j*DT,cut='out' if j==n-1 else 'hold' if j==r-1 else 'end' if j==len(self.q)-1 else '',
                    grid=errors[j],geo_mm=gerr(m),recent=np.sqrt(np.mean(curves[max(0,j-39):j+1]**2)),
                    scaled=np.linalg.norm((m.beta-self.b)/SCALE),active_index=pos[j],
                    return_frozen=self.predict(m,slice(r,None)) if j<r else None))
        return d,trace
