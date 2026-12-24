"""C2 physical reference families. Build only from already executed reference jets."""
import numpy as np
V=np.deg2rad([22.5,37.5])
ACC=np.deg2rad([75.,150.])
def evaluate(x,T,t,jerk=False):
    # Quintic Hermite interpolation including both velocity and acceleration.
    dt=T/(len(x)-1)
    s=np.clip(np.asarray(t)/dt,0,len(x)-1)
    i=np.clip(s.astype(int),0,len(x)-2)
    u=(s-i)[...,None]
    q,v,a=np.split(x[i],3,axis=-1)
    q1,v1,a1=np.split(x[i+1],3,axis=-1)
    b=dt*v;c=.5*dt*dt*a
    p=q1-q-b-c;w=dt*v1-b-2*c;y=dt*dt*a1-2*c
    d=10*p-4*w+.5*y;e=-15*p+7*w-y;f=6*p-3*w+.5*y
    result=[q+u*(b+u*(c+u*(d+u*(e+u*f)))),
        (b+u*(2*c+u*(3*d+u*(4*e+5*u*f))))/dt,
        (2*c+u*(6*d+u*(12*e+20*u*f)))/dt**2]
    if jerk:result.append((6*d+u*(24*e+60*u*f))/dt**3)
    return np.concatenate(result,axis=-1)
def reverse(x):
    return x[::-1]*[1,1,-1,-1,1,1]
def scaled(x,T,Tnew):
    a=T/Tnew
    return x*np.repeat([1,a,a*a],2)
def progress(x):
    d=np.r_[0,np.cumsum(np.linalg.norm(np.diff(x[:,:2],axis=0),axis=1))]
    return d/d[-1]
def bykey(key,y,at):
    # Monotone movements only. Average near-flat interior bins, preserve physical endpoints.
    assert np.diff(key).min()>-1.e-8
    k,i,n=np.unique(np.round(np.maximum.accumulate(key),9),return_index=True,return_counts=True)
    val=np.add.reduceat(y,i)/n
    val[0],val[-1]=y[0],y[-1]
    return np.interp(at,k,val)
def smoothmap(x,dt,sigma):
    # Monotone convolution followed by a quintic endpoint taper (q, v, a frozen).
    n=int(np.ceil(4*sigma/dt));s=np.arange(-n,n+1)*dt
    g=np.exp(-.5*(s/sigma)**2);g/=g.sum()
    y=np.convolve(np.pad(x,(n,n),mode='edge'),g,mode='valid')
    y=x[0]+(y-y[0])*((x[-1]-x[0])/(y[-1]-y[0]))
    m=min(int(.16/dt),len(y)//3)
    w=np.arange(m)/m;w=w**3*(10+w*(-15+6*w))
    y[:m]=y[0]+w*(y[:m]-y[0]);y[-m:]=y[-1]+w[::-1]*(y[-m:]-y[-1])
    v=np.gradient(y,dt);a=np.gradient(v,dt)
    v[[0,-1]]=a[[0,-1]]=0
    return np.c_[y,v,a]
def shape(D,R,mode='mix',h=0.,k=0.,bumps=()):
    T=(len(D)-1)*.005;U=(len(R)-1)*.005
    t=np.linspace(0,T,len(D));s=t/T
    M=reverse(R)
    assert np.max(abs(M[[0,-1]]-D[[0,-1]]))<1e-9
    Z=scaled(evaluate(M,U,s*U),U,T)
    if mode=='G':
        y=D.copy()
        y[:,1::2]=smoothmap(bykey(M[:,0],M[:,1],D[:,0]),.005,.085)
    elif mode=='T':
        # Map D arc length to M arc progress. Time map smoothed before chain rule.
        rho=np.interp(s,np.linspace(0,1,len(M)),progress(M))
        a,b,c=smoothmap(bykey(progress(D),t,rho),.005,.12).T
        y=evaluate(D,T,a)
        y[:,4:]=y[:,4:]*b[:,None]**2+y[:,2:4]*c[:,None]
        y[:,2:4]*=b[:,None]
    else:y=D+np.tile([h,k],3)*(Z-D)
    for axis,center,width,amp in bumps:
        z=(s-center)/width;w=np.maximum(1-z*z,0)
        dt=width*T
        y[:,axis::2]+=np.deg2rad(amp)*np.c_[w**4,-8*z*w**3/dt,8*(7*z*z-1)*w**2/dt**2]
    assert np.max(abs(y[[0,-1]]-D[[0,-1]]))<1e-7
    y[[0,-1]]=D[[0,-1]]
    return y
def limits(y):
    return np.max(np.abs(y[:,2:4])/V,axis=0).tolist()+np.max(np.abs(y[:,4:])/ACC,axis=0).tolist()
