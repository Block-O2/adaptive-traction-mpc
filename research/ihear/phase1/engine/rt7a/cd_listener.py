"""Isolated measurement worker. The only return value is an eligible snapshot."""
import os,sys,socket,json,time
os.sched_setaffinity(0,{int(sys.argv[1])})
import numpy as np
from continuous import Learner,Snapshot
s=socket.socket(fileno=0)
def unpack(msg):
    a=np.frombuffer(msg,dtype=np.float64)
    assert len(a)==16
    return Snapshot(a[1:5],a[5:],int(a[0]))
def encode(x):
    if isinstance(x,np.generic):return x.item()
    if isinstance(x,np.ndarray):return x.tolist()
    raise TypeError()
agent=None
taps=[];times=[];active=[];offers=[]
while True:
    m=s.recv(1024)
    if not m:break
    if len(m)==16*8:
        model=unpack(m)
        if agent is None:
            agent=Learner(model)
            s.send(b'READY')
        else:
            assert model.version==agent.live.version+1
            agent.live=model
        continue
    a=np.frombuffer(m,dtype=np.float64)
    assert a.shape==(27,) and a[0]==len(taps)
    tick=time.monotonic_ns()
    out=agent.step(a[1],a[3:21],a[21:])
    if out is not None:
        q=np.r_[a[0],out.version,out.H,out.beta]
        s.send(q.tobytes())
        offers.append(q.tolist())
    times.append([tick-int(a[2]),time.monotonic_ns()-tick])
    taps.append(a)
    active.append(agent.live.version)
if agent is not None:
    np.savez_compressed('stream.npz',samples=taps,ns=times,active=active)
    with open('events.json','w') as f:
        json.dump(dict(events=agent.events,offers=offers,edges=agent.stream.edges,solves=agent.solves,
            errors=agent.errors,frames=len(taps),final=agent.live.version),f,default=encode,allow_nan=False)
