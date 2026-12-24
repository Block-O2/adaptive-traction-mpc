"""Per-axis distance and admissible bounds for one normal constant-jerk action."""
from fractions import Fraction as F
from math import ceil
import numpy as np
from period44 import H

h=F(H)
RELEASE=F(.035)


def phi(x,A):
    n=ceil(x/A)
    return n*x-A*n*(n-1)/2


def distance(v,a,A,V):
    """Minimum reference travel under the registered V >= H*A."""
    if V<h*A:
        raise ValueError('UNREGISTERED_BRAKING_SPEED_SCALE')
    if not 0<=v<=V or abs(a)>A or (v==0 and a<0):
        return None
    s=v/h+a/2
    if s<0:
        b=a+h*a*a/(2*v)
        if b>A:
            return None
        return h*h*(s-a/6+phi(s+b,A))
    b=-min(A,s)
    if a>0 and v+h*a*a/(2*(a-b))>V:
        return None
    return h*h*(phi(s,A)-a/6)


def motion_bounds(q,v,a,A,V,rom):
    """Exact endpoints of the same half-space intersection as feasible_range."""
    low,high=-A,A
    for bound in (F(0),V):
        times=[F(1)]
        if a:
            t=2*(bound-v)/(h*a)
            if 0<t<1:
                times.append(t)
        bs=[a+2*((bound-v)/h-a*t)/(t*t) for t in times]
        if bound==0:low=max(low,max(bs))
        else:high=min(high,min(bs))
    base=q+h*v+h*h*a/3
    return max(low,6*(rom[0]-base)/h**2),min(high,6*(rom[1]-base)/h**2)


def inward(bad,good,feasible):
    # Only used on the monotone side of the distance minimum. Return a
    # feasible representative; an exact isolated contact stays in the pool.
    for _ in range(65):
        if float(good)==float(bad):break
        mid=(good+bad)/2
        if feasible(mid):good=mid
        else:bad=mid
    return good,bad


class AxisRoom:
    def __init__(self,q,v,a,goal,A,sign,tol,lo,hi,V,rom,held):
        self.sign=sign=int(sign)
        self.A=A=F(A)
        self.V=V=F(V)
        self.a=a=sign*a
        v=sign*v
        self.room=room=sign*(F(goal)-q)
        self.s=s=v/h+a/2
        self.lo,self.hi=1.,-1.
        self.edges={}
        self.outer_b=None
        self.rest_z=None
        self.failure='EMPTY_BRAKING_DOMAIN'
        low,high=motion_bounds(sign*q,v,a,A,V,sorted(sign*F(r) for r in rom))
        if held:
            # The registered rest position may be on either side of center.
            if low<=0<=high and a==v==0:
                self.lo=self.hi=0.
                self.outer_b=(F(0),F(0))
                self.edges[0.]=F(0)
            return
        if low>high or not 0<=v<=V or abs(a)>A:
            self.failure='EMPTY_ACTION_DOMAIN'
            return
        if distance(v,a,A,V) is None:return
        cap=room/h**2-s+a/6
        if cap<0:return
        raw_low,raw_high=low,high
        max_x=s+high
        if max_x>=0:
            nmax=max(1,ceil(max_x/A))
            xmax=min((cap+A*n*(n-1)/2)/n for n in range(1,nmax+1))
            high=min(high,xmax-s)
        if cap==0:
            low=max(low,-s)
        if low>high:return
        best=-min(s,A) if s>=0 else a+h*a*a/(2*v)
        anchor=max(low,min(high,best))
        if not self.legal_end(anchor):return
        outer_low,outer_high=low,high
        if not self.legal_end(low):
            low,outer_low=inward(low,anchor,self.legal_end)
        if not self.legal_end(high):
            high,outer_high=inward(high,anchor,self.legal_end)
        self.outer_b=(outer_low,outer_high)
        zlow,zhigh=(low-a)/A,(high-a)/A
        self.lo,self.hi=float(zlow),float(zhigh)
        # Preserve the original search labels when they agree to rounding.
        if low==raw_low and abs(self.lo-lo)<=np.spacing(max(1.,abs(lo))):
            self.lo=float(lo)
        if high==raw_high and abs(self.hi-hi)<=np.spacing(max(1.,abs(hi))):
            self.hi=float(hi)
        if self.lo>self.hi or zlow==zhigh:
            self.lo,self.hi=float(zlow),float(zhigh)
        self.edges={self.lo:(low-a)/h,self.hi:(high-a)/h}
        if low<=-s<=high and abs(room-h*h*(s-a/6))<=F(tol):
            label=max(self.lo,min(self.hi,float((-s-a)/A)))
            self.edges[label]=(-s-a)/h
            if s==0 and (v or a):
                self.rest_z=label

    def released_bounds(self):
        """Outer directed end accelerations, including the producer's release sign."""
        if self.outer_b is None:
            return None
        lo,hi=self.outer_b
        lo=max(lo,-2*h*self.s/(h+RELEASE))
        return (lo,hi) if lo<=hi else None

    def legal_end(self,b):
        d=distance(h*(self.s+b/2),b,self.A,self.V)
        return d is not None and h*h*(self.s+(b-self.a)/6)+d<=self.room

    def jerk(self,z):
        if z in self.edges:return self.sign*self.edges[z]
        return z*self.sign*float(self.A)/H

    def allows(self,j):
        return self.legal_end(self.a+self.sign*F(j)*h)

    def axis_grid(self):
        return np.unique(np.r_[np.linspace(self.lo,self.hi,5),np.clip(0.,self.lo,self.hi),list(self.edges)])

