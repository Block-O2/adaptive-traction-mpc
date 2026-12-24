"""No patient label, controller object, phase, prior fit or shared memory."""
import os,sys,time,socket,json,dataclasses as dc
os.sched_setaffinity(0,{int(sys.argv[1])})
import numpy as np
from identifier import Identifier
from qp import Config

def encode(a):
    if dc.is_dataclass(a):return dc.asdict(a)
    if isinstance(a,np.ndarray):return a.tolist()
    if isinstance(a,np.generic):return a.item()
    raise TypeError(type(a))

rx=socket.socket(fileno=0)
ident=Identifier(Config())
samples=[];timing=[];active=[];fits=[]
while True:
    data=rx.recv(1024)
    if not data:break
    a=np.frombuffer(data,dtype=np.float64)
    if a.shape!=(27,) or a[0]!=len(samples):raise ValueError('sequence')
    begin=time.monotonic_ns();cpu=time.thread_time_ns()
    m=ident.step(a[1],a[3:21],a[21:])
    timing.append([begin-int(a[2]),time.monotonic_ns()-begin,time.thread_time_ns()-cpu])
    samples.append(a)
    active.append(np.r_[m.fit,m.H,m.beta,m.z])
    if ident.latest and ident.latest.fit==len(samples)-1:
        fits.append(np.r_[a[0],ident.latest.H,ident.latest.beta,ident.latest.z,ident.diag[:5]])
np.savez_compressed('stream.npz',samples=samples,ns=timing,active=active,fits=fits,
            obs=ident.hist.observations[:len(samples)])
with open('events.json','w') as file:
    json.dump(dict(cfg=ident.cfg,geometries=ident.geometries,decisions=ident.events,solves=ident.solves,
        errors=ident.errors,kkt=ident.maxkkt,times=ident.times,versions=ident.versions,blocked=ident.blocked,
        frames=len(samples),cpu=list(os.sched_getaffinity(0))),file,allow_nan=False,default=encode)
