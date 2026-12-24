"""Measurement-only sufficient statistics, conditional on ONE immutable geometry.
Rows are [10 dynamics columns, nuisance Fx Fz My, observed moment+soft]."""
import math
import numpy as np
from mechanics import H0,DT,G,soft,state

KEEP=[0,1,3,4,5,6,7,8,9,10]
def lift(H):
    E=np.eye(11)[:,KEEP]
    E[2,3]=H[2]/G
    return E

def kernels(n):
    assert n in (20,40)
    f,z=np.zeros((2,n+1))
    for a in range(1 if n==20 else n//2):
        j=n-a
        f[a:j+1]+=1
        f[[a,j]]-=.5
        z[a]-=1/DT
        z[j]+=1/DT
    return np.stack([f,z])/sum(f)
KERNEL={n:kernels(n) for n in [20,40]}

# Compact samples [cx,cp,x,y,sin(y)u(u-v),tau1,tau2,J1x,J1z,J2x,J2z;
#                   u,v,c(2u-v),-cu,x,y]. Rebuilt from the same interface observations.
def samples(obs,H):
    q,v,t=state(obs,H)
    x,y=q.T
    u,w=v.T
    c=np.cos(y)
    a=x-y
    jx,jz=H[3]*np.sin(a),-H[3]*np.cos(a)
    return np.column_stack((np.cos(x),np.cos(a),x,y,np.sin(y)*u*(u-w),t+soft(q,v),
                  -H[2]*np.sin(x)-jx,H[2]*np.cos(x)-jz,jx,jz,u,w,c*(2*u-w),-c*u,x,y))

def one(o,H):
    # Scalar equivalent of samples, avoiding a tiny batched solve every 5 ms.
    px,pz,ex,ez,vx,vz,omega,fx,_,fz,_,my,_=o
    hx,hz,L,s=H
    x=math.atan2(pz-hz-s*ez,px-hx-s*ex)
    phi=math.atan2(ez,ex)
    y=x-phi
    c=math.cos(y)
    jx,jz=s*math.sin(phi),-s*math.cos(phi)
    ax,az=-L*math.sin(x)-jx,L*math.cos(x)-jz
    aa=ax*ax+az*az+1
    ab=ax*jx+az*jz-1
    bb=jx*jx+jz*jz+1
    b1,b2=ax*vx+az*vz-omega,jx*vx+jz*vz+omega
    det=aa*bb-ab*ab
    u,w=(b1*bb-b2*ab)/det,(b2*aa-b1*ab)/det
    def limit(q,v):
        lo=max(0,(math.pi/36-1e-9-q)/(math.pi/36))
        hi=max(0,(q-2*math.pi/3-1e-9)/(math.pi/36))
        return 25*(lo**3-hi**3)+2*(lo**2*max(-v,0)-hi**2*max(v,0))
    return (math.cos(x),math.cos(phi),x,y,math.sin(y)*u*(u-w),
            ax*fx+az*fz-my+limit(x,u),jx*fx+jz*fz+my+limit(y,w),
            ax,az,jx,jz,u,w,c*(2*u-w),-c*u,x,y)

def expand(f,z,L):
    a=np.zeros((len(f),2,14))
    a[:,0,0]=z[:,0]
    a[:,0,1]=-z[:,1]
    a[:,1,1]=z[:,1]-z[:,0]
    a[:,0,2]=f[:,0]
    a[:,0,3]=f[:,1]+L/G*z[:,2]
    a[:,1,3]=-f[:,1]+L/G*(z[:,3]+f[:,4])
    a[:,0,4]=f[:,2]
    a[:,1,5]=f[:,3]
    a[:,0,6]=a[:,1,7]=-1.
    a[:,0,8]=z[:,4]
    a[:,1,9]=z[:,5]
    a[:,0,10:12]=f[:,7:9]
    a[:,1,10:12]=f[:,9:11]
    a[:,:,12]=[-1.,1.]
    a[:,:,13]=f[:,5:7]
    return a

def row(buf,n,L):
    k=KERNEL[n]
    a=k[0]@buf[:,:11]
    b=k[1]@buf[:,11:]
    f,g=a[1]+L/G*b[2],-a[1]+L/G*(b[3]+a[4])
    return np.array([[b[0],-b[1],a[0],f,a[2],0,-1,0,b[4],0,a[7],a[8],-1,a[5]],
                     [0,b[1]-b[0],0,g,0,a[3],0,-1,0,b[5],a[9],a[10],1,a[6]]])

def batch(buf,n,stride,L):
    # Window convolutions via two cumulative sums, also for the nested integral.
    # K_f is the convolution of (20,21) box filters and the trapezoidal edge.
    f,z=buf[:,:11],buf[:,11:]
    def box(a,k):
        t=np.empty((len(a)+1,a.shape[1]))
        t[0]=0
        np.cumsum(a,axis=0,out=t[1:])
        return t[k:]-t[:-k]
    F=(f[1:]+f[:-1])*.5
    if n==20:
        v=box(F,n)/n
        b=(z[n:]-z[:-n])/(DT*n)
    else:
        v=box(box(F,20),21)/420
        r=box(z,20)
        b=(r[21:]-r[:-21])/(420*DT)
    return expand(v[::stride],b[::stride],L)

def radial(obs,h):
    u=obs[:,2:4]
    p=obs[:,:2]-h[:2]-h[3]*u/np.linalg.norm(u,axis=1)[:,None]
    return np.linalg.norm(p,axis=1)-h[2]

def geometry(obs,h):
    p=obs[:,:2]
    d=obs[:,2:4]
    e=d/np.linalg.norm(d,axis=1)[:,None]
    penalty=np.diag((.000075/np.array([.02,.02,.04,.04]))**2)*len(p)
    def compute(x):
        a=p-x[:2]-x[3]*e
        r=np.linalg.norm(a,axis=1)
        f=r-x[2]
        c=x-H0
        return f@f+c@penalty@c,f,a/r[:,None]
    loss,f,u=compute(h)
    for _ in range(6):
        J=np.column_stack((-u,-np.ones(len(u)),-np.sum(u*e,axis=1)))
        step=np.linalg.solve(J.T@J+penalty,-(J.T@f+penalty@(h-H0)))
        if np.linalg.norm(step)<1e-8:break
        for _ in range(6):
            v=np.clip(h+step,[-.08,-.01,.32,.16],[.08,.16,.55,.44])
            new,g,w=compute(v)
            if new<loss:
                h,loss,f,u=v,new,g,w
                break
            step*=.5
        else:break
    spectrum=np.linalg.svd(J,compute_uv=False)/math.sqrt(len(J))
    return h,math.sqrt(f@f/len(f)),spectrum

class History:
    def __init__(self,n,stride,capacity):
        self.n,self.stride=n,stride
        self.observations=np.empty((capacity,13))
        self.cache=np.empty((capacity,17))
        self.S=np.zeros((14,14))
        self.H=H0.copy()
        self.version=self.count=0
        self.begin=16  # skip the first 80 ms of interface inversion for dynamics
        self.last=-1

    def rebuild(self,h):
        self.version+=1
        self.H=h.copy()
        k=self.last+1
        self.cache[:k]=samples(self.observations[:k],h)
        if k>self.begin+self.n:
            r=batch(self.cache[self.begin:k],self.n,self.stride,h[2])
            self.count=len(r)
            U=r.reshape(-1,14)
            self.S=U.T@U
        else:
            self.count=0
            self.S.fill(0.)

    def push(self,o):
        self.last+=1
        j=self.last
        self.observations[j]=o
        self.cache[j]=one(o,self.H)
        if j<self.begin+self.n or (j-self.begin-self.n)%self.stride:return False
        a=row(self.cache[j-self.n:j+1],self.n,self.H[2])
        self.S+=a.T@a
        self.count+=1
        return True
