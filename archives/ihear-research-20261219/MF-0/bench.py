from core import *
from time import perf_counter_ns
import platform,gc,tracemalloc
rng=np.random.default_rng(12427)
size=251
def build(K):
 q=np.radians(np.indices((size,size)).reshape(2,-1).T*.5)
 return K.calc('L0',q,None,None).reshape(size,size,6)
def interp(tab,q):
 t=q*(360/np.pi)
 if np.min(t)<0 or np.max(t)>250+1e-10:raise ValueError('outside ROM')
 ij=np.minimum(t.astype(np.int64),249)
 i,j=ij.T
 u,v=(t-ij).T
 u=u[:,None];v=v[:,None]
 return (1-u)*((1-v)*tab[i,j]+v*tab[i,j+1])+u*((1-v)*tab[i+1,j]+v*tab[i+1,j+1])
def summarize(x):
 values=np.percentile(x,[50,95,99,100])
 return dict(zip(['median_us','p95_us','p99_us','max_us'],values))
H,_,_=archive()
z=load(out/'bench_input.npz');q,v,a,w=(z[n] for n in ['q','v','a','w'])
m=model(H['S0']);K=Kernel(m);table0=build(K)
res=w[0]-K.calc('Full',q[:1],v[:1],a[:1])[0]
timings=[];stats=[];errors=[]
# Paired call order randomized, data and indexing outside the timed block
def run(n,fns,R):
 result={}
 for k,f in fns.items():
  for _ in range(15):result[k]=f()
 gc.collect();gc.disable()
 labels=list(fns);samples=np.zeros((R,len(labels)))
 try:
  for r in range(R):
   for j in rng.permutation(len(labels)):
    f=fns[labels[j]]
    t=perf_counter_ns();y=f();elapsed=perf_counter_ns()-t
    samples[r,j]=elapsed/1000
 finally:gc.enable()
 for k,x in zip(labels,samples.T):
  tracemalloc.start();tmp=fns[k]();peak=tracemalloc.get_traced_memory()[1];tracemalloc.stop()
  stats.append(dict(n=n,model=k,repeats=R,peak_bytes_traced=peak,out_bytes=tmp.nbytes,**summarize(x)))
  timings.extend(dict(n=n,model=k,rep=i,us=t) for i,t in enumerate(x))
run(0,{'precompute':lambda:build(K)},100)
for n in (1,5,125,180,4096):
 idx=rng.choice(len(q),n)
 x,y,z1=q[idx],v[idx],a[idx]
 fns={k:lambda k=k:K.calc(k,x,y,z1,res) for k in KINDS+['M0']}
 fns.update(LUT=lambda:interp(table0,x),source=lambda:src.wrench_batch(m,x,y,z1),sourceM0=lambda:src.wrench_batch(m,x,y,z1)+res)
 assert np.max(abs(fns['Full']()-fns['source']()))<1e-8
 run(n,fns,1000 if n<1000 else 250)
for i,h in H.items():
 if i in ['S4','P00']:continue
 kernel=Kernel(model(h));tab=build(kernel)
 for domain,points in [('task_mid',np.indices((230,220)).reshape(2,-1).T*.5+[5.25,10.25]),('task_random',rng.uniform([5,10],[120,120],(10000,2))),('rom_mid',np.indices((250,250)).reshape(2,-1).T*.5+.25)]:
  x=np.radians(points)
  t=kernel.calc('L0',x,None,None);y=interp(tab,x);err=abs(fm(t)-fm(y))
  errors.append(dict(case=i,domain=domain,n=len(x),Fmax=err[:,0].max(),Mmax=err[:,1].max(),F95=np.percentile(err[:,0],95),M95=np.percentile(err[:,1],95),vector_F_max=norm((y-t)[:,:3]).max(),vector_M_max=norm((y-t)[:,3:]).max()))
save('timing',stats);save('latency_raw',timings);save('interpolation',errors)
import scipy,matplotlib
(out/'environment.json').write_text(json.dumps(dict(platform=platform.platform(),cpu=next(s for s in Path('/proc/cpuinfo').read_text().splitlines() if 'model name' in s),cores=sorted(os.sched_getaffinity(0)),python=sys.version,executable=sys.executable,numpy=np.__version__,scipy=scipy.__version__,matplotlib=matplotlib.__version__,pandas=pd.__version__,threads={k:os.getenv(k) for k in ['OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS']}),indent=2))
manifest('bench')
print(pd.DataFrame(stats).round(3).to_string(index=False))
print(pd.DataFrame(errors).groupby('domain').max())

