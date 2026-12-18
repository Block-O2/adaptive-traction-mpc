"""Short serial measurement of eligible vCPUs. No model, admission or actuation."""
from localpin import *
import numpy as np,csv
out=Path(os.environ['CL_RUN'])
orig=os.sched_getaffinity(0)
a=sample();time.sleep(.6);pre=loads(a,sample())
available=sorted(i for i in orig if i!=2 and pre[i]<=.35)
def calc():
    x=np.array([[1.1,.1],[.02,.95]])
    b=np.array([.17,-.45]);y=np.array([.1,-.2]);u=0
    for j in range(320):
        z=np.linalg.solve(x,y) + b * .2
        u+=np.linalg.norm(z)+np.sum(z)
        if not np.all(np.isfinite(z)):raise ValueError()
    return u
warm=calc()
details=[];hc=160
try:
    for j in range(4):
        for i in (available if j%2==0 else available[::-1]):
            os.sched_setaffinity(0,{i});calc()
            a=time.monotonic_ns();b=time.thread_time_ns()
            assert calc()==warm
            c=time.thread_time_ns();d=time.monotonic_ns()
            details.append(dict(cpu=i,j=j,pre=pre[i],start_ns=a,end_ns=d,cpu_ms=(c-b)*1e-6,wall=(d-a)*1e-6))
finally:os.sched_setaffinity(0,orig)
with (out/'timing.csv').open('w') as f:
    w=csv.DictWriter(f,fieldnames=details[0]);w.writeheader();w.writerows(details)
print(sorted((round(np.median([r['wall'] for r in details if r['cpu']==i]),3).item(),i) for i in available))
print('pre',pre)
