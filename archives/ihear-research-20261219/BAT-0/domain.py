"""Complete closed intervals in velocity and time. No duration grid."""
import numpy as np
from fractions import Fraction as F
from math import sqrt
from world import H,V,A,ROM
L=np.longdouble
def exact_prefix(v,a,u,V,A):
    h=F(H); b=6*(u-v)/h-3*a
    if not(0<=v<=V and 0<=u<=V and -A<=a<=A):return False
    if b:
        x=-a/b
        if 0<x<1 and not 0<=v+h*a*x*(3-x)/6<=V:return False
        z=(b-a)/(2*b)
        if 0<z<1 and abs((1-z)*(a+b*z))>A:return False
    return True

def one(D,v,a,V,A):
    """D is the exact difference of binary64 phase coordinates."""
    v,a,V,A=map(float,(v,a,V,A))
    if D<0 or v<0 or v>V or abs(a)>A:return None,'initial'
    if D==0 and v==a==0:return (0.,0.),'hold'
    v0,a0,Vm,Am=map(L,(v,a,V,A))
    h=L(H)
    low=-2*Am-a0-2*np.sqrt(Am*(Am+a0))
    high=2*Am-a0+2*np.sqrt(Am*(Am-a0))
    if a:
        gap=Vm-v0 if a>0 else v0
        if gap==0:return None,'prefix'
        if 3*gap<h*abs(a0):
            y=6*gap/(h*abs(a0))
            z=2*y/(3+np.sqrt(9-4*y))
            if a>0:high=min(high,-a0/z)
            else:low=max(low,-a0/z)
    lo=max(L(0),v0+h*(low+3*a0)/6)
    hi=min(Vm,v0+h*(high+3*a0)/6)
    vv,aa,vm,am,hh=map(F,(v,a,V,A,H))
    free=D-hh*vv/2-hh*hh*aa/12
    if free<0 or lo>min(hi,2*L(float(free))/h):return None,'prefix'
    # Minimum distance of this sufficient tail family = 5 u^2/(4 A).
    f=L(free.numerator)/L(free.denominator)
    cap=2*f/(h/2+np.sqrt(h*h/4+5*f/Am))
    hi=min(hi,cap)
    def legal(n):
        u=F(n)
        return exact_prefix(vv,aa,u,vm,am) and free-hh*u/2>=5*u*u/(4*am)
    l,r=float(lo),float(hi)
    for _ in range(8):
        if legal(l):break
        l=float(np.nextafter(l,np.inf))
    else:return None,'hull' if hi==cap else 'prefix'
    for _ in range(8):
        if legal(r):break
        r=float(np.nextafter(r,-np.inf))
    else:return None,'hull' if hi==cap else 'prefix'
    if l>r:return None,'hull'
    # Correct a nearest-even endpoint that rounded inwards by one bin.
    n=float(np.nextafter(l,-np.inf))
    if legal(n):l=n
    n=float(np.nextafter(r,np.inf))
    if legal(n):r=n
    return (l,r),'ok'

def bounds(x):
    q=x.ph.physical(x.st)[0]
    if not np.isfinite([q,x.target,x.st.v,x.st.a]).all() or np.any(np.minimum(q,x.target)<ROM[:,0]) or np.any(np.maximum(q,x.target)>ROM[:,1]):
        return None,'rom'
    result=[]
    for goal,p,v,a,vm,am in zip(x.goal,x.st.p,x.st.v,x.st.a,V,A):
        box,why=one(F(goal)-F(p),v,a,vm,am)
        if box is None:return None,why
        result.append(box)
    return np.array(result),'ok'

def intervals(d,u,V,A):
    d,u,V,A=np.broadcast_arrays(*[np.asarray(z,dtype=L) for z in (d,u,V,A)])
    hold=(d==0)&(u==0)
    ok=((d>0)|hold)&(u>=0)&(u<=V)&(A>0)&(V>0)&np.isfinite(d+u+V+A)
    with np.errstate(invalid='ignore',divide='ignore'):
        l=np.where(hold,0,np.maximum(3*d/(V+u),30*d/(np.sqrt(25*u*u+60*A*d)+5*u)))
        r=np.where(u==0,np.inf,3*d/u)
        disc=100*u*u-60*A*d
        root=np.sqrt(np.maximum(disc,0))
        b=np.where(disc>0,30*d/(10*u+root),np.inf)
        e=np.where(disc>0,(10*u+root)/(2*A),np.inf)
    left=np.stack([l,np.maximum(l,e)],-1)
    right=np.stack([np.minimum(r,b),r],-1)
    good=ok[...,None]&(left<=right)&np.isfinite(left)
    return np.where(good,left,np.inf),np.where(good,right,-np.inf)

def first(l,r):
    i=l.argmin(-1)[...,None]
    lo=np.take_along_axis(l,i,-1)[...,0]
    hi=np.take_along_axis(r,i,-1)[...,0]
    # Smallest representable duration rounded toward the inside of the interval.
    t=lo.astype(float)
    t=np.where(t.astype(L)<lo,np.nextafter(t,np.inf),t)
    return np.where(t.astype(L)<=hi,t,np.nan)

def solve_times(x,U):
    h=L(H);u=U.astype(L)
    d=x.goal.astype(L)-x.st.p-h*(x.st.v+u)/2-h*h*x.st.a.astype(L)/12
    l,r=intervals(d,u,V,A)
    ind=first(l,r)
    ll=np.maximum(l[:,0,:,None],l[:,1,None,:]).reshape(-1,4)
    rr=np.minimum(r[:,0,:,None],r[:,1,None,:]).reshape(-1,4)
    both=first(np.where(ll<=rr,ll,np.inf),rr)
    return np.concatenate([ind,np.repeat(both[:,None],2,axis=1)]),np.vstack([d,d])

def grid(box,n=5,center=None):
    if center is None:
        axes=[np.unique(np.r_[np.linspace(l,r,n),0.] if l<=0<=r else np.linspace(l,r,n)) for l,r in box]
    else:
        axes=[]
        for (l,r),z in zip(box,center):
            step=(r-l)/8
            vals=np.array([z-step,z,z+step])
            axes.append(np.unique(vals[(vals>=l)&(vals<=r)]))
    pairs=np.stack(np.meshgrid(*axes,indexing='ij'),-1).reshape(-1,2)
    if center is not None:
        # include only pairs not in the first grid
        coarse=grid(box)
        pairs=pairs[~np.all(pairs[:,None]==coarse,axis=-1).any(axis=1)]
    return np.ascontiguousarray(pairs)
