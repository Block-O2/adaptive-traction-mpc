"""Conditional 10-D parameters. Feasible-start active set and ROM polygon adapted
from HI3-A/constrained.py. No unconstrained clipping of fitted coefficients."""
from dataclasses import dataclass
import numpy as np
from mechanics import H0,B0,SCALE,basis,design,margin
from integral import KEEP,lift,expand,KERNEL
def envelope(center):
    # g beta <= h, inscribed regular 64-gons in the two endpoint Lorentz cones
    E=np.eye(11)
    sel=[0,1,2,3,4,5,6,9,10]
    g=list(E[sel])+list(-E[sel])
    h=list(1.65*center[sel])+list(-.45*center[sel])
    for j in [5,6]:
        g.extend([E[j+2]-.6*E[j],-E[j+2]-.3*E[j]])
        h.extend([0.,0.])
    R=np.cos(np.pi/64)
    for c in [1.,np.cos(np.deg2rad(125))]:
        u,v,w=E[0]+2*c*E[2],-E[1]-c*E[2],E[1]
        theta=np.arange(64)*2*np.pi/64
        g.extend(np.outer(np.cos(theta),u-w)+np.outer(np.sin(theta),2*v)-R*(u+w))
        h.extend([-2*R*.03]*64)
    g=np.array(g)
    return g,np.array(h)


def solve(P,q,A,b):
    """Starting point zero is feasible, including on a previously active face."""
    I=[]
    z=np.zeros(len(P))
    if b.min() < -1e-8:raise ValueError('infeasible anchor')
    for _ in range(60):
        if I:
            U=A[I]
            H=np.empty((len(P)+len(I),)*2)
            H[:len(P),:len(P)]=P
            H[len(P):,:len(P)]=U
            H[:len(P),len(P):]=U.T
            H[len(P):,len(P):]=0.
            r=np.linalg.solve(H,np.concatenate((q,b[I])))
            x,mu=r[:len(z)],r[len(z):]
        else:
            x=np.linalg.solve(P,q)
        if np.max(A@x-b)>1e-9:
            d=A@(x-z)
            ratios=np.full_like(b,np.inf)
            np.divide(b-A@z,d,out=ratios,where=d>1e-12)
            ratios[I]=np.inf
            j=int(np.argmin(ratios))
            if not np.isfinite(ratios[j]):raise ValueError('no feasible step')
            z+=max(0,ratios[j])*(x-z)
            I.append(j)
            continue
        if I and mu.min() < -1e-9:
            z=x
            I.pop(int(mu.argmin()))
            continue
        stat=P@x-q
        err=0.
        if I:
            stat+=U.T@mu
            err=max(float(-mu.min()),float(np.max(abs((U@x-b[I])*mu))))
        err=max(err,np.max(abs(stat)),np.max(A@x-b))
        if err>1e-7 or not np.isfinite(err):raise ValueError('KKT')
        return x,len(I),err
    raise ValueError('iterations')

# Deterministic design states, independent of any measurements or scoring grid.
Q=np.deg2rad([[6,10],[25,35],[50,45],[70,60],[90,102],[120,120]])
REF=np.vstack([design(Q,np.tile([.5*k,.4*k],(6,1)),
                      np.tile([a,-a],(6,1))) for k in [-1,1] for a in [-1.,1.]]).reshape(-1,11)

@dataclass(frozen=True)
class Config:
    model:str='L6'
    n:int=40
    hz:int=50
    mode:str='smooth'
    ridge:float=.012
    step:float=.68
    jump:float=3.2
    nuisance:bool=True
    robust:bool=True
    gate:bool=True
    geom:bool=True

@dataclass(frozen=True)
class Model:
    H:np.ndarray
    theta:np.ndarray
    z:np.ndarray
    version:int
    fit:int
    @property
    def beta(self):
        return lift(self.H)@self.theta

def axes(name,H):
    # S10 = L6 with shrunk (spring intercept, independent inertia) directions.
    center,D,_=basis('P8' if name=='S10' else name,H)
    if name=='S10':
        D=np.column_stack((D[:,:6],.35*D[:,6:],.5*np.diag(SCALE)[:,:2]))
    return center[KEEP],D[KEEP]

def initial(cfg):
    c,D=axes(cfg.model,H0)
    return Model(H0.copy(),c,np.zeros(D.shape[1]),0,-1)

class Problem:
    """Cache constraints between geometry/active-model changes."""
    def __init__(self,cfg,H,active):
        self.H=H
        self.cfg=cfg
        self.z=active.z
        self.center,self.D=axes(cfg.model,H)
        self.anchor=self.center+self.D@self.z
        self.E=lift(H)
        self.g,self.h=envelope(self.E@self.center)
        delta=self.E@self.anchor-active.beta
        U=[self.g]
        b=[self.h-self.g@(self.E@self.anchor)]
        if cfg.step:
            U.extend([np.eye(11),-np.eye(11)])
            b.extend([cfg.step*SCALE-delta,cfg.step*SCALE+delta])
        if cfg.jump:
            U.extend([REF,-REF])
            out=REF@delta
            b.extend([cfg.jump-out,cfg.jump+out])
        self.A=np.vstack(U)@self.E@self.D
        self.b=np.concatenate(b)
        self.I=np.eye(self.D.shape[1])

    def fit(self,history):
        C=history.S/history.count
        S=C[:10,:10]
        P=self.D.T@S@self.D
        rhs=self.D.T@(C[:10,13]-S@self.anchor)-self.cfg.ridge**2*self.z
        eig,V=np.linalg.eigh(P)
        sig=np.sqrt(np.maximum(0,eig))
        keep=sig>=.075
        H=P+self.cfg.ridge**2*self.I
        if self.cfg.mode=='hard':
            V=V[:,keep]
            if not V.shape[1]:raise ValueError('no direction')
            y,n,err=solve(V.T@H@V,V.T@rhs,self.A@V,self.b)
            dz=V@y
        else:
            if self.cfg.mode=='smooth':
                # Tikhonov penalty on the CHANGE, continuous at repeated eigenvalues.
                H+= (V*(.035**2/(1+(sig/.05)**2)))@V.T
            dz,n,err=solve(H,rhs,self.A,self.b)
        z=self.z+dz
        m=Model(self.H,self.center+self.D@z,z,history.version,history.last)
        return m,(n,err,int(keep.sum()),sig[0],sig[-1])

def bias_test(history,center):
    # Can bounded *constant* X/Z force and Y moment offsets alone explain
    # deviations from the shape prior? This nuisance fit is never a published state.
    C=history.S/history.count
    P=C[10:13,10:13]
    q=C[10:13,13]-C[10:13,:10]@center
    cap=np.array([1.6,1.6,.16])
    u,n,_=solve(P+np.eye(3)*1e-8,q,np.vstack((np.eye(3),-np.eye(3))),np.tile(cap,2))
    v=np.concatenate((center,u,[-1]))
    return float(np.sqrt(max(0.,v@C@v))),u

def drift_test(history,center):
    """Conservative alternative hypothesis: bounded affine bias plus a few bad
    blocks. No values from this fit enter the issued dynamics or observer."""
    data=history.cache[history.begin:history.last+1]
    n=len(data)//41
    buf=data[:41*n].reshape(n,41,17)
    f,z=KERNEL[40]
    r=expand(f@buf[:,:,:11],z@buf[:,:,11:],history.H[2])
    e=r[:,:,13]-r[:,:,:10]@center
    t=np.linspace(0,1,n)[:,None,None]
    J=r[:,:,10:13]
    scale=np.tile([1.6,1.6,.16],2)
    U=np.concatenate((J*(1-t),J*t),axis=2)*scale
    A=np.vstack((np.eye(6),-np.eye(6)))
    k=max(1,n-int(.18*n))
    ids=np.arange(n)
    for _ in range(2):
        X=U[ids].reshape(-1,6)
        x,_,_=solve(X.T@X+.0002*np.eye(6),X.T@e[ids].ravel(),A,np.ones(12))
        loss=np.sum((e-U@x)**2,axis=1)
        ids=np.argsort(loss)[:k]
    return float(np.sqrt(loss[ids].mean()))
