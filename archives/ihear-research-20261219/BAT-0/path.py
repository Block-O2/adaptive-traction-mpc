"""Vectorized reference evaluation and exact assembly for the winner."""
from world import *
from domain import exact_prefix
from math import comb
from reference_kernel import simultaneous_internal_zero
from dataclasses import replace

class Batch:
    def __init__(self,x,U=None,T=None,d=None,s=None):
        self.x=x;self.s=s
        if s is not None:
            self.U=self.T=np.full((1,2),np.nan)
            self.edges=np.array([[0.]+list(np.cumsum([float(piece_time(p)) for p in s.plan.pieces]))])
            self.edges[0,-1]=s.duration_s
            self.co=[]
            for p in s.plan.pieces:
                length=piece_time(p)
                jets=np.zeros((7,4,2))
                for j,c in enumerate(p.coefficients):
                    for k,y in enumerate(c):
                        for m in range(min(k,3)+1):
                            if m:y=y*(k-m+1)/length
                            jets[k-m,m,j]=float(y)
                self.co.append(jets)
        else:
            self.U=U; self.T=T
            self.c=(3*d/np.where(T==0,1,T)-U).astype(float)
            self.edges=np.column_stack((np.zeros(len(U)),np.full(len(U),H),H+np.sort(T,axis=1)))
            v,a=x.st.v,x.st.a
            self.B=3*(U-v)-2*H*a
            self.D=2*(v-U)+H*a
            self.p1=x.st.p+H*(v+U)/2+H*H*a/12
        self.end=self.edges[:,-1]
    def parts(self,split):
        e=self.edges
        if split:e=np.sort(np.column_stack((e,np.minimum(C,self.end))),axis=1)
        ii,jj=np.where(np.diff(e)>0)
        return ii,e[ii,jj],e[ii,jj+1]
    def eval(self,i,t):
        """Flattened ragged sample grid, with separate time maps per axis."""
        x=self.x
        if self.s is not None:
            e=self.edges[0]
            k=np.searchsorted(e[1:-1],t,side='right')
            jets=np.empty((len(t),4,2))
            for b,co in enumerate(self.co):
                use=k==b
                if not use.any():continue
                z=((t[use]-e[b])/float(piece_time(self.s.plan.pieces[b])))[:,None,None]
                y=co[-1]
                for c in co[-2::-1]:y=y*z+c
                jets[use]=y
            p,v,a,j=jets.transpose(1,0,2)
        else:
            p,v,a,j=np.empty((4,len(t),2))
            pre=t<H
            if pre.any():
                z=t[pre,None]/H
                b,d=self.B[i[pre]],self.D[i[pre]]
                p0,v0,a0=x.st.p,x.st.v,x.st.a
                p[pre]=p0+H*z*(v0+z*(H*a0/2+z*(b/3+z*d/4)))
                v[pre]=v0+z*(H*a0+z*(b+z*d))
                a[pre]=a0+z*(2*b+3*d*z)/H
                j[pre]=(2*b+6*d*z)/H**2
            tail=~pre
            if tail.any():
                m=i[tail];T=self.T[m];u=self.U[m];c=self.c[m]
                dur=np.where(T==0,1.,T)
                # Endpoints are analytic identities. A finished axis has a constant piece.
                done=(t[tail,None]>=H+T)
                z=np.where(done,1.,(t[tail,None]-H)/dur)
                B=10*(c-u);D=-2*B;E=10*c-15*u;G=4*u
                pp=self.p1[m]+dur*z*(u+z*z*(B/3+z*(D/4+z*(E/5+z*G/6))))
                p[tail]=np.where(done,x.goal,pp)
                v[tail]=u*(1-z)**4*(1+4*z)+10*c*z*z*(1-z)**2
                a[tail]=20*z*(1-z)*(c*(1-2*z)-u*(1-z)**2)/dur
                j[tail]=np.where(done,0.,(2*B+z*(6*D+z*(12*E+20*G*z)))/dur**2)
        sign=x.sign
        return x.ph.start+sign*p,sign*v,sign*a,sign*j

def motion_mask(x,U,T,d):
    # All internal extrema of v and a plus endpoints. Tail via convex hull.
    v,a=x.st.v,x.st.a
    b=6*(U.astype(np.longdouble)-v)/np.longdouble(H)-3*a.astype(np.longdouble)
    with np.errstate(divide='ignore',invalid='ignore'):
        z=-a/b;w=(b-a)/(2*b)
        vv=np.where((z>0)&(z<1),v+np.longdouble(H)*a*z*(3-z)/6,v)
        aa=np.where((w>0)&(w<1),(1-w)*(a+b*w),a)
        c=3*d/np.where(T==0,1,T)-U
        # Equalities prone to rounding are rechecked exactly before acceptance.
        legal=(U>=0)&(U<=V)&(vv>=0)&(vv<=V)&(abs(aa)<=A)&(d>=0)&(c>=0)&(c<=V)
        legal &= (5*np.maximum(c,abs(c-U))<=T.astype(np.longdouble)*A)
    stop=(U==0).all(1)&(d>0).any(1)
    return legal.all(1)&~stop&np.isfinite(T).all(1)

def compose(c,a,b):
    if a==0 and b==1:return c
    if a==0:return tuple(y*b**i for i,y in enumerate(c))
    return tuple(b**j*sum(comb(i,j)*c[i]*a**(i-j) for i in range(j,len(c))) for j in range(len(c)))

def assemble(batch,k):
    """No re-fitting. Exact rational binary64 inputs, coefficients and piece lengths."""
    if batch.s is not None:return batch.s
    x=batch.x; u=batch.U[k]; t=batch.T[k]
    p=prefix(x.st,u,H)
    if simultaneous_internal_zero(p):raise ValueError('internal_rest')
    tails=[];times=[]
    for j in range(2):
        T,U,vm,am,v,a,goal=map(F,(t[j],u[j],V[j],A[j],x.st.v[j],x.st.a[j],x.goal[j]))
        if not exact_prefix(v,a,U,vm,am):raise ValueError('exact_prefix')
        start=sum(p.coefficients[j]);d=goal-start
        if T==0:
            if d or U:raise ValueError('zero_tail')
            tails.append((start,))
        else:
            c=3*d/T-U
            if d<0 or not 0<=c<=vm or 5*max(c,abs(c-U))>am*T:raise ValueError('exact_hull')
            tails.append((start,T*U,F(0),10*T*(c-U)/3,5*T*(U-c),T*(2*c-3*U),2*T*U/3))
        times.append(T)
    pieces=[p];now=F(0)
    if max(times)>0 and not any(u):raise ValueError('restart')
    for end in sorted(set(times)-{F(0)}):
        dur=end-now
        co=tuple(compose(c,now/T,dur/T) if now<T else (sum(c),) for c,T in zip(tails,times))
        pieces.append(ExactPiece(float(dur),co,dur));now=end
    return wrap(ExactPlan(tuple(pieces)),x.ph,TaskPhase(x.phase),Phase(x.ph.start,x.target))

def suffix(x):
    if x.held is None:return None,'absent'
    if x.proof!=(x.held.digest,V.tobytes(),A.tobytes(),ROM.tobytes()):return None,'identity'
    if x.source is None or x.source>x.epoch or not 0<=x.elapsed<x.held.duration_s:return None,'expired'
    if not np.array_equal(x.held.candidate.q_waypoint_rad,x.target):return None,'target'
    s=x.held.suffix(x.elapsed)
    if not agrees(s,x) or s.candidate.phase.value!=x.phase or not np.array_equal(x.ph.start,s.coordinates.start):return None,'join'
    return s,'pending'
