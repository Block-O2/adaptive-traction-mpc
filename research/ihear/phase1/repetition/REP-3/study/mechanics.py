"""P00 inverse dynamics, cuff allocator & allocation relaxation. All arrays in SI."""
import numpy as np
L=.254*1.72
l=.233*1.72
r=.72*l
m1=.099*75
m2=(.046+.014)*75
d1=.433*L
d2=.430*l
B=m2*d2*d2+m2*(.3*l)**2
A=m1*(d1*d1+(.3*L)**2)+m2*L*L+B
C=m2*L*d2
G1=9.81*(m1*d1+m2*L)
G2=9.81*m2*d2
rest=np.radians([5.,10.])
margin=np.pi/36
def norm(x):return np.linalg.norm(x,axis=-1)
def rms(x):return np.sqrt(np.mean(x*x))
def terms(q,v,a):
    h,k=q.T;u,w=v.T;x,y=a.T
    c=C*np.cos(k)
    th=G2*np.cos(h-k)
    lo=np.maximum((margin-1e-9-q)/margin,0)
    hi=np.maximum((q-np.radians(125)+margin-1e-9)/margin,0)
    return dict(I=np.c_[(A+2*c)*x-(B+c)*y,B*y-(B+c)*x],
        C=C*np.sin(k)[:,None]*np.c_[w*w-2*u*w,u*u],
        G=np.c_[G1*np.cos(h)+th,-th],K=10*(q-rest),D=5*v,
        S=25*(hi**3-lo**3),SD=2*(hi**2*np.maximum(v,0)+lo**2*np.minimum(v,0)))
def energy(q,v):
    h,k=q.T;u,w=v.T
    c=C*np.cos(k)
    return dict(T=.5*((A+2*c)*u*u+B*w*w-2*(B+c)*u*w),U=G1*np.sin(h)+G2*np.sin(h-k),
        elastic=5*((q-rest)**2).sum(1),soft=(25*margin/4*((np.maximum((margin-1e-9-q)/margin,0))**4+np.maximum((q-np.radians(125)+margin-1e-9)/margin,0)**4)).sum(1))
def radial(q,W):
    h=q[:,0]
    return W[:,0]*np.cos(h)+W[:,2]*np.sin(h)
def tangent(q,W):
    h=q[:,0]
    return W[:,2]*np.cos(h)-W[:,0]*np.sin(h)
def measured_tau(q,W):
    tang=tangent(q,W);k=q[:,1]
    knee=W[:,4]-r*(np.cos(k)*tang+np.sin(k)*radial(q,W))
    return np.c_[L*tang-knee,knee]
def coefficients(q,tau):
    f=tau.sum(1)/L
    return f,tau[:,1]+r*np.cos(q[:,1])*f,r*np.sin(q[:,1])
def minimum_norm():
    R=.045
    positions=np.array([[x,R*np.cos(i*np.pi/2),R*np.sin(i*np.pi/2)] for x in [-.03,-.01,.01,.03] for i in range(4)])
    B=np.vstack([np.tile(np.eye(3),(1,16)),np.concatenate([np.cross(x,np.eye(3)).T for x in positions],axis=1)])
    return B.T@np.linalg.inv(B@B.T)
P=minimum_norm()
# W_cuff resolved in sagittal plane. Symmetric 4x4 cylinder.
alpha=1+1/16
beta=(P[:,4]**2).sum()
def allocate(q,tau,ratio=1):
    f,m,b=coefficients(q,tau)
    x=-ratio*beta*b*m/(1+ratio/16+ratio*beta*b*b)
    h=q[:,0]
    z=np.zeros(len(q))
    return np.c_[x*np.cos(h)-f*np.sin(h),z,x*np.sin(h)+f*np.cos(h),z,m+b*x,z]
def patches(q,W):
    co=np.cos(q[:,0]-q[:,1]);si=np.sin(q[:,0]-q[:,1])
    def rotate(v):
        x,y,z=v.T
        return np.c_[co*x+si*z,y,co*z-si*x]
    return (np.c_[rotate(W[:,:3]),rotate(W[:,3:])]@P.T).reshape(-1,16,3)
def surface(q,W):
    f=patches(q,W);d=norm(f)
    e=norm(d)
    return dict(surface_rms=rms(e),surface_peak=e.max(),patch_peak=d.max(),patch_share_peak=(d.max(1)/d.sum(1)).max(),
        patch_norm_sum_mean=d.sum(1).mean(),patch_peak_rms=np.sqrt((d*d).mean(0)).max())
def margins(q):
    # Vectorized rigid_table_reference.RigidTableReferenceEnvelopeV1
    h,k=q.T;phi=h-k;s=np.sin(phi)
    knee=.06209750170616579+.4368908666686368*np.sin(h)
    cuff=knee+.2885474410797591*s
    def cylinder(za,zb,u,radius):
        return np.minimum(za,zb)-radius*np.sqrt(np.maximum(0,1-u*u))-.012
    a=cuff-.04*s;b=cuff+.04*s
    z=-np.cos(phi);flange=cuff-.14*z
    return np.c_[np.full(len(q),.0001),knee+np.minimum(.46*s,0)-.045-.012-.001,
                 cylinder(a,b,s,.058),cylinder(a,b,s,.012),cylinder(flange,flange+.082*z,z,.018)]
def bounds(q,tau,T,peak,budget):
    # Dual solution, weights of JF and JM are identical at each node.
    f,m,b=coefficients(q,tau)
    tr=lambda v: np.trapezoid(v,dx=T/(len(q)-1))
    M=np.abs(m);B=np.abs(b)
    cap=np.sqrt(np.maximum(0,peak**2-f*f))
    u=np.minimum(cap,M/np.maximum(B,1e-30))
    base=dict(peak_floor=abs(f).max(),JF_floor=tr(abs(f)),JM_at_floor=tr(M),budget=budget,peak_cap=peak)
    if abs(f).max()>peak+1e-9:return dict(**base,status='peak_infeasible')
    minimum=tr(M-B*u);base['JM_min']=minimum
    if minimum>budget+1e-8:return dict(**base,status='moment_infeasible')
    def at(lam):
        z=lam*B
        return np.where(z>=1,u,np.minimum(u,abs(f)*z/np.sqrt(np.maximum(1-z*z,1e-30))))
    hi=0.
    if tr(M)>budget:
        hi=1.
        while tr(M-B*at(hi))>budget+1e-12 and hi<1e10:hi*=2
        lo=0.
        for _ in range(54):
            mid=(hi+lo)*.5
            if tr(M-B*at(mid))>budget:lo=mid
            else:hi=mid
    x=at(hi)
    F=np.hypot(f,x)
    return dict(**base,status='ok',dual=hi,JF_lower=tr(F),JM=tr(M-B*x),peak=F.max(),residual=hi*(budget-tr(M-B*x)))
