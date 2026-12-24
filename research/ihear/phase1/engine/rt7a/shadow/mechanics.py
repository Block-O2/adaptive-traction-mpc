"""Adapted from HI3-A/model.py. 11-column notation is used for evaluation and integral unit tests."""
import numpy as np

H0=np.array([0.,.062,.43688,.2885472])
B0=np.array([1.4508174768147026,.19868084092008,.338787595728,33.064998596820004,7.607366586,
             10.,10.,np.pi/3.6,np.pi/1.8,5.,5.])
G=9.81
DT=.005
NAMES='a b d g1 g2 k1 k2 rho1 rho2 bv1 bv2'.split()
SCALE=.2*B0
SCALE[7:9]=1.
def perp(t):return np.stack((-np.sin(t),np.cos(t)),-1)
def direc(t):return np.stack((np.cos(t),np.sin(t)),-1)
def dot(a,b):return np.sum(a*b,axis=-1)
def rms(x):return float(np.sqrt(np.mean(np.sum(x*x,axis=-1))))
def soft(q,v):
    w=np.deg2rad(5.)
    lo=np.maximum(0,(w-1e-9-q)/w)
    hi=np.maximum(0,(q-np.deg2rad(120.)-1e-9)/w)
    return 25*(lo**3-hi**3)+2*(lo**2*np.maximum(-v,0)-hi**2*np.maximum(v,0))

def mass(q,b):
    c=b[2]*np.cos(q[:,1])
    return np.stack((b[0]+2*c,-b[1]-c,-b[1]-c,np.full_like(c,b[1])),1).reshape(-1,2,2)

def design(q,v,acc):
    x,y=q.T
    u,w=v.T
    h,k=acc.T
    c,s=np.cos(y),np.sin(y)
    r=np.zeros((len(x),2,11))
    r[:,0,0]=h
    r[:,0,1]=-k
    r[:,1,1]=k-h
    r[:,0,2]=c*(2*h-k)+s*w*(w-2*u)
    r[:,1,2]=-c*h+s*u*u
    r[:,0,3]=np.cos(x)
    r[:,0,4]=np.cos(x-y)
    r[:,1,4]=-r[:,0,4]
    r[:,0,5]=x
    r[:,1,6]=y
    r[:,0,7]=-1
    r[:,1,8]=-1
    r[:,0,9]=u
    r[:,1,10]=w
    return r

def rows(q,v,tau,n=20,stride=4,kind="int",dt=DT):
    """Right edge time is the first usable timestamp. Include the known ROM layer."""
    i=np.arange(0,len(q)-n,stride)
    j=i+n
    T=n*dt
    y=tau+soft(q,v)
    if kind=="fd":return design(q[i],v[i],(v[j]-v[i])/T),y[i],i,j
    f=design(q,v,v*0)
    f[:,0,2]=0
    f[:,1,2]=np.sin(q[:,1])*v[:,0]*(v[:,0]-v[:,1])
    # Antiderivative part in each column (including viscous terms).
    z=np.zeros_like(f)
    z[:,0,0]=v[:,0]
    z[:,0,1]=-v[:,1]
    z[:,1,1]=v[:,1]-v[:,0]
    z[:,0,2]=np.cos(q[:,1])*(2*v[:,0]-v[:,1])
    z[:,1,2]=-np.cos(q[:,1])*v[:,0]
    z[:,0,9]=q[:,0]
    z[:,1,10]=q[:,1]
    f[:,:,9:]=0
    def av(a):
        b=np.cumsum(a,axis=0)
        return (b[j]-b[i]+.5*(a[i]-a[j]))/n
    if kind=='int':return av(f)+(z[j]-z[i])/T,av(y),i,j
    assert kind=='weak'
    # Sum of nested integral identities. Piecewise-linear trapezoidal test function.
    A=np.zeros_like(z[i])
    b=np.zeros_like(y[i])
    for l in range(n//2):
        a=i+l
        h=j-l
        A+=(z[h]-z[a])/dt+(f[a]+f[h])*.5
        b+=(y[a]+y[h])*.5
        if l==0:cf=np.cumsum(f,axis=0);cy=np.cumsum(y,axis=0)
        A+=cf[h-1]-cf[a]
        b+=cy[h-1]-cy[a]
    norm=sum(n-2*l for l in range(n//2))
    return A/norm,b/norm,i,j

def jac(q,H):
    p=H[3]*perp(q[:,0]-q[:,1])
    J=np.empty((len(q),3,2))
    J[:,:2,0]=p+H[2]*perp(q[:,0])
    J[:,:2,1]=-p
    J[:,2]=[-1.,1.]
    return J

def torque(q,w,H):
    return np.einsum('nki,nk->ni',jac(q,H),w[:,[0,2,4]])

def state(obs,H):
    # p_x,p_z, rotated local x projected onto X/Z, v_x,v_z, omega_y, measured wrench
    t=obs[:,:2]-H[:2]-H[3]*obs[:,2:4]
    x=np.arctan2(t[:,1],t[:,0])
    q=np.c_[x,x-np.arctan2(obs[:,3],obs[:,2])]
    J=jac(q,H)
    jt=J.transpose(0,2,1)
    v=np.linalg.solve(jt@J,jt@obs[:,4:7,None])[:,:,0]
    return q,v,torque(q,obs[:,7:],H)

def geometry(obs,prior_mm=.1,mode="map"):
    """Short-arc MAP. Return the data-only Jacobian separately from prior rows."""
    p=obs[:,:2]
    u=obs[:,2:4]/np.linalg.norm(obs[:,2:4],axis=1)[:,None]
    H=H0.copy()
    scale=np.array([.02,.02,.04,.04])
    def eval_at(h):
        a=p-h[:2]-h[3]*u
        d=np.linalg.norm(a,axis=1)
        e=a/d[:,None]
        return d-h[2],np.c_[-e,-np.ones(len(a)),-dot(e,u)]
    if mode!="fixed":
        R=np.diag(prior_mm*.001*np.sqrt(len(p))/scale)
        for _ in range(25):
            f,J=eval_at(H)
            A=np.vstack([J,R])
            b=np.r_[f,R@(H-H0)]
            step=np.linalg.lstsq(A,-b,rcond=None)[0]
            if np.linalg.norm(step)<1e-11:break
            for frac in (.5**np.arange(12)):
                h=np.clip(H+frac*step,[-.35,-.05,.3,.14],[.35,.3,.56,.48])
                if np.linalg.norm(np.r_[eval_at(h)[0],R@(h-H0)])<np.linalg.norm(b):
                    H=h
                    break
            else:break
    f,J=eval_at(H)
    return H,J,np.sqrt(np.mean(f*f))

def prior(H,shape=True):
    b=B0.copy()
    if shape:
        l=H[2]/H0[2]
        b[:3]*=l*l
        b[3:5]*=l
    b[2]=H[2]*b[4]/G
    return b

MODELS=['fixed','shape','M1','S3','J5','L6','P8','C10','TS10','H10','HS10','F11']
def basis(name,H,shape=True):
    b=prior(H,shape)
    D=np.diag(SCALE)
    if name=='fixed':return B0.copy(),D[:,:0],[]
    if name=='shape':return b,D[:,:0],[]
    if name=='F11':return b,D,NAMES
    if name in ('H10','HS10'):
        # Correlated prior = three common scales plus small independent departures.
        _,C,names=basis('C10',H,shape)
        A=np.linalg.lstsq(C,basis('S3',H,shape)[1],rcond=None)[0]
        return b,C@np.linalg.cholesky(A@A.T+.2**2*np.eye(10)),['z'+str(k) for k in range(10)]
    if name in ('C10','TS10'):
        D[2,4]=H[2]*D[4,4]/G
        return b,np.delete(D,2,axis=1),NAMES[:2]+NAMES[3:]
    # One group corresponds to a 20% change. Identical changes reproduce the grouped prior.
    E=np.diag(.2*b)
    m=E[:,:5].sum(1)
    K=E[:,5:7]+E[:,7:9]
    B=E[:,9:]
    if name=='M1':return b,m[:,None],['M']
    if name=='S3':return b,np.c_[m,K.sum(1),B.sum(1)],['M','K','B']
    if name=='J5':return b,np.c_[m,K,B],['M','K1','K2','B1','B2']
    # Segment mass scales with prior shape. L1 may have changed, s is not used as L2.
    dist=np.zeros(11)
    dist[:5]=.2*np.array([b[1]+4.5*H[2]**2,b[1],b[2],G*4.5*H[2],b[4]])
    prox=m-dist
    Q=np.c_[prox,dist,K,B]
    names=['prox','dist','K1','K2','B1','B2']
    if name=='L6':return b,Q,names
    assert name=='P8'
    return b,np.c_[Q,D[:,7:9]],names+['off1','off2']

def margin(b):
    return np.min(np.linalg.eigvalsh(mass(np.array([[0.,0.],[0.,np.deg2rad(125.)]]),b)))
def feasible(b):
    return (margin(b)>=.03 and min(b[2:7])>0 and min(b[9:])>=0 and
            np.all((b[7:9]>=-.3*b[5:7])&(b[7:9]<=.6*b[5:7])))
