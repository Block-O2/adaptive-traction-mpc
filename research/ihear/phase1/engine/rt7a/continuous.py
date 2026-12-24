"""Measurement-only C3-C. No access to trial names, controller phases or simulated state."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'shadow'))
from dataclasses import dataclass
import numpy as np
from mechanics import H0,B0,margin,DT,SCALE
from observer import Observer
from integral import samples,one,batch,row,radial,geometry,lift
from qp import Config,Problem,initial,Model,solve,REF

@dataclass(frozen=True)
class Snapshot:
    H:np.ndarray
    beta:np.ndarray
    version:int

def snapshot(b):
    g=b['effective_geometry']
    H=np.r_[np.array(g['origin_world_m'])[[0,2]]+g['hip_plane_m'],g['thigh_length_m'],g['knee_to_cuff_in_cuff_m'][0]]
    assert not np.any(b['state_residual_weights_nm']) and not b['deployable_truth_consumed']
    return Snapshot(H,np.array(b['beta']),int(b['sequence']))

class Stream:
    """Remove isolated sensor steps, quarantine the complete inversion transient.
    A confirmed opposite edge cancels both steps. No edits to the control sensors."""
    def __init__(self,capacity):
        self.data=np.empty((capacity,13))
        self.raw=np.empty((capacity,3))
        self.ok=np.ones(capacity,dtype=bool)
        self.until=-1
        self.delta=np.zeros(3)
        self.edges=[]
        self.ob=Observer()
        self.noisy=False
    def push(self,i,r,w):
        self.raw[i]=w[::2]
        a=self.raw
        if i in (36,100) or i%200==199:
            self.noisy=np.median(abs(np.diff(a[max(0,i-160):i,1],n=2)))>.11
        if i>=36:
            z=a[i]-2*a[i-1]+a[i-2]
            threshold=np.array([3.5,4.,.42]) if self.noisy else np.array([.85,.72,.09])
            if np.any(abs(z)>threshold) and (not self.edges or i-self.edges[-1][0]>2):
                if self.edges and i-self.edges[-1][0]<81 and np.linalg.norm((self.delta+z)/threshold)<1.2:
                    self.delta.fill(0)
                else:self.delta+=z
                self.edges.append((i,self.delta.copy()))
                self.until=i+62
        x=w.copy()
        x[::2]-=self.delta
        self.ok[i]=i>self.until
        self.data[i]=self.ob.push(r,x)

def rms(x):return float(np.sqrt(np.mean(np.sum(x*x,axis=-1))))
def measure(obs,m,bias=None):
    v=batch(samples(obs,m.H),40,41,m.H[2])
    if bias is not None:v[:,:,13]-=v[:,:,10:13]@bias
    return np.linalg.norm(v[:,:,:10]@m.beta[[0,1,3,4,5,6,7,8,9,10]]-v[:,:,13],axis=1),rms(radial(obs,m.H)[:,None])*1000

class Learner:
    """50 Hz IRLS fit with a second, rolling hypothesis. The reference for
    validation is the actual deployment, never the last fitted proposal."""
    def __init__(self,active,capacity=6001):
        self.live=active
        self.stream=Stream(capacity)
        self.h=H0.copy()
        self.i=-1
        self.cache=np.empty((capacity,17))
        self.rows=np.empty((capacity//4+1,2,14))
        self.count=self.solves=self.errors=self.gen=0
        self.pending=[]
        self.events=[]
        self.history=[]
        self.geometries=[]
        self.setup()
    def setup(self):
        self.gen+=1
        cfg=Config(step=0,jump=0)
        self.qp=Problem(cfg,self.h,initial(cfg))
    def update_geo(self):
        s=self.stream
        part=s.data[8:self.i+1:2][s.ok[8:self.i+1:2]]
        if len(part)<60:return
        h,err,sv=geometry(part,self.h)
        self.geometries.append((self.i,err,*sv,*h))
        if err>.00035 or sv[1]<.004 or np.linalg.norm(h-self.h)<.000005:return
        self.h=h
        self.setup()
        self.cache[:self.i+1]=samples(s.data[:self.i+1],h)
        v=batch(self.cache[16:self.i+1],40,4,h[2])
        self.rows[:len(v)]=v
        self.count=len(v)
    def fit(self,u,anchor=None):
        p=self.qp
        X=u[:,:,:10]@p.D
        y=u[:,:,13]-u[:,:,:10]@p.center
        N=len(y)
        x=X.reshape(-1,6)
        w=np.ones(N)
        base=np.zeros(6) if anchor is None else anchor
        reg=np.array([.012]*6) if anchor is None else np.array([.48,.48,.025,.025,.045,.045])
        for j in range(3):
            wx=x.T*np.repeat(w,2)/w.sum()
            P=wx@x
            rhs=wx@y.ravel()
            q=rhs+reg*reg*base
            M=P+np.diag(reg*reg)
            z=np.linalg.solve(M,q)
            e=np.linalg.norm(X@z-y,axis=1)
            floor=.055
            scale=max(floor,2.8*np.median(e))
            w=1/(1+(e/scale)**4)
        if np.max(p.A@z-p.b)>0:z,_,_=solve(M,q,p.A,p.b)
        sig=np.sqrt(np.maximum(np.linalg.eigvalsh(P),0))
        m=Model(self.h,p.center+p.D@z,z,self.gen,self.i)
        return m,sig[0],rms((X@z-y)*np.sqrt(w[:,None]))
    def diagnose(self,u,err):
        # Compare two explanations with the same six physical directions.
        # The nuisance estimate never goes to the controller.
        p=self.qp
        X=u[:,:,:10]@p.D
        y=(u[:,:,13]-u[:,:,:10]@p.center).ravel()
        x=X.reshape(-1,6)
        def solve_aux(a,reg):
            z=np.linalg.solve(a.T@a+np.diag(reg),a.T@y)
            return z,rms((a@z-y).reshape(-1,2))
        def make(z):
            return Model(self.h,p.center+p.D@z,z,self.gen,self.i)
        if not self.stream.noisy and .012<err<.09:
            A=np.c_[x,u[:,:,10:13].reshape(-1,3)]
            z,r=solve_aux(A,[.0005]*6+[.00025,.00025,.015])
            if (r<min(.006,.28*err) and .55<np.linalg.norm(z[6:8])<1.95
                and abs(z[-1])<.175 and np.max(p.A@z[:6]-p.b)<=0):
                return ('offset',make(z[:6]),r,z[6:])
        if err<.035 or len(u)<180:return
        # A change in K or damping can leave both masses identifiable.
        # Fit a smooth transition in the same basis and test the post-change
        # six-vector on entirely unseen blocks. No change schedule is supplied.
        best=None
        for j in range(50,len(u)-65,12):
            ramp=np.clip((np.arange(len(u))-j)/40,0,1)
            a=np.c_[x,x[:,2:]*np.repeat(ramp*ramp*(3-2*ramp),2)[:,None]]
            z,r=solve_aux(a,[.008]*6+[.012]*4)
            if best is None or r<best[0]:best=(r,z)
        if best:
            r,z=best
            post=z[:6].copy()
            post[2:]+=z[6:]
            if r<min(.06,.40*err) and np.max(p.A@post-p.b)<=0:
                return ('change',make(post),r,None)
    def candidates(self):
        s=self.stream
        u=self.rows[:self.count]
        if s.edges:
            bad=np.r_[0,np.cumsum(~s.ok[:self.i+1])]
            end=56+4*np.arange(self.count)
            u=u[bad[end+1]==bad[end-40]]
        if not len(u):return
        m,sv,err=self.fit(u)
        self.solves+=1
        self.history.append((self.i,m,sv,err))
        if self.i<640 or self.i%80 or not s.ok[self.i] or len(u)<120:return
        test=self.diagnose(u,err)
        options=[('long',m,sv,err,None)]
        if test:
            kind,v,res,bias=test
            options=[(kind,v,sv,res,bias)]
        elif len(u)>=216 and err>.055:
            a=self.fit(u[:-135])[0]
            recent=self.fit(u[-135:],a.z)
            if recent[2]<.6*err:options.append(('recent',*recent,None))
        self.pending.append((self.i,self.live,options))
    def validate(self,start,old,options):
        s=self.stream
        obs=s.data[start+41:start+205]
        if old.version!=self.live.version or not np.all(s.ok[start+1:start+205]):return
        winner=None
        for kind,m,sv,err,bias in options:
            ea,ga=measure(obs,old,bias)
            en,gn=measure(obs,m,bias)
            gain=ea-en
            jump=rms((REF@(m.beta-old.beta)).reshape(-1,2))
            same=next((x for i,x,_,_ in reversed(self.history) if i<=start-80),None)
            drift=rms((REF@(m.beta-same.beta)).reshape(-1,2))
            a,b=rms(ea[:,None]),rms(en[:,None])
            min_gain=.060 if s.noisy else .030
            if margin(m.beta)<.03 or not np.isfinite(m.beta).all():reason='mass'
            elif gn>max(.16,ga+.03):reason='geometry'
            elif sv<.06:reason='weak'
            elif kind=='long' and drift>max(.10,.18*jump):reason='unstable'
            elif a-b<max(min_gain,.20*a) or np.min(gain)<-.012:reason='heldout'
            elif b>max(.085,.42*a) or err>max(.105,.29*a):reason='misfit'
            elif jump>max(.21,5*(a-b)):reason='transfer'
            elif kind=='recent' and err>.08:reason='transient'
            else:reason='eligible'
            event=dict(i=self.i,fit=start,base=old.version,kind=kind,bias=None if bias is None else bias.tolist(),sv=sv,err=err,drift=drift,jump=jump,
                       old=a,new=b,ga=ga,gn=gn,min_gain=min(gain),reason=reason)
            self.events.append(event)
            if reason=='eligible' and (winner is None or b<winner[0]):winner=(b,event,m)
        if winner:
            _,e,m=winner
            e['reason']='offer'
            return Snapshot(m.H.copy(),m.beta.copy(),old.version+1)
    def step(self,t,r,w):
        self.i+=1
        i=self.i
        if not i:self.t0=t
        if not np.isfinite(t) or abs(t-self.t0-i*DT)>1e-7:raise ValueError('clock')
        s=self.stream
        s.push(i,r,w)
        self.cache[i]=one(s.data[i],self.h)
        if i>=56 and i%4==0:
            self.rows[self.count]=row(self.cache[i-40:i+1],40,self.h[2])
            self.count+=1
            if i>=160 and i%80==0:self.update_geo()
            try:self.candidates()
            except (ValueError,np.linalg.LinAlgError):self.errors+=1
        if self.pending and i==self.pending[0][0]+204:return self.validate(*self.pending.pop(0))
