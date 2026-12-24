from core import *
H,phys,names=archive()
rng=np.random.default_rng(1209)
meta=[];stats=[];check=[];components=[];fields={}
dx=np.radians(.5)
Q=np.stack(np.meshgrid(np.arange(5,120.1,.5),np.arange(10,120.1,.5),indexing='ij'),axis=-1)
q=np.radians(Q.reshape(-1,2))
def grad(z):return np.stack(np.gradient(z.reshape(Q.shape[:2]),dx,edge_order=2),axis=-1).reshape(-1,2)
def compare(y,y0):
 c=(y*y0).sum()/(y0*y0).sum()
 return c,norm((y-c*y0).ravel())/norm(y.ravel())
zero=np.zeros_like(q)
def record_field(i,kind,w,base):
 f,m=fm(w).T;f0,m0=fm(base).T
 g=grad(f);g0=grad(f0)
 mask=(norm(g)>1)&(norm(g0)>1)
 ang=np.rad2deg(np.arccos(np.clip((g*g0).sum(1)[mask]/(norm(g)[mask]*norm(g0)[mask]),-1,1)))
 L=f<=np.quantile(f,.1);L0=f0<=np.quantile(f0,.1)
 cf,ef=compare(f,f0);cv,ev=compare(w[:,:3],base[:,:3]);cm,em=compare(m,m0)
 stats.append(dict(case=i,kind=kind,c=cf,nrmse=ef,vector_c=cv,vector_nrmse=ev,moment_c=cm,moment_nrmse=em,angle50=np.median(ang),angle95=np.percentile(ang,95),weak_excluded=1-mask.mean(),jaccard=(L&L0).sum()/(L|L0).sum(),F10=np.percentile(f,10),Fmin=f.min(),Fmax=f.max(),Mmin=m.min(),Mmax=m.max(),lowMmedian=np.median(m[L]),lowH=q[L,0].mean()*180/np.pi,lowK=q[L,1].mean()*180/np.pi,grad95=np.percentile(norm(g),95),Mgrad95=np.percentile(norm(grad(m)),95)))
 fields[i+'_'+kind]=w[:,[0,2,4]].reshape(*Q.shape[:2],3)
seen={};ref={}
for i,h in H.items():
 m=model(h);g=m.geometry
 j=seen.setdefault(mid(h),i)
 meta.append(dict(case=i,name=names[i],canonical=j,model=mid(h),physical=json.dumps(phys[i],sort_keys=True),L=g.thigh_length_m,r=g.cuff_distance_m,hip=json.dumps(g.hip_plane_m.tolist()),belief=json.dumps(h)))
 if j!=i:continue
 K=Kernel(m)
 test=np.vstack((np.radians([[0,0],[125,125],[5,10],[120,120],[90,40]]),rng.uniform(0,np.radians(125),(123,2))))
 V=rng.uniform(-1.2,1.2,test.shape);A0=rng.uniform(-5,5,test.shape)
 for kind in KINDS:
  z=np.zeros_like(test)
  v=V if kind in ('L1','Full') else z
  a=A0 if kind=='Full' else z
  if kind=='G0':
   tau=pieces(m,test,v,a)['gravity']
   scalar_w=np.array([m.allocate_generalized_action(b,r)['wrench_world'] for b,r in zip(tau,test)])
   batch=scalar_w
  else:
   scalar_w=np.array([scalar(m,*u) for u in zip(test,v,a)])
   batch=src.wrench_batch(m,test,v,a)
  w=K.calc(kind,test,v,a)
  ep=np.max(abs(w-scalar_w));eb=np.max(abs(w-batch))
  check.append(dict(case=i,kind=kind,n=len(w),scalar_max=ep,batch_max=eb))
  assert max(ep,eb)<1e-8,(i,kind,ep,eb)
 for sg,title in [(1,'out'),(-1,'back')]:
  v=zero+sg*np.array([.30,.32]);a=zero+sg*np.array([.7,1.])
  for name,tau in pieces(m,q,v,a).items():
   ft=project(m,q,tau)
   for k,y in zip('FM',ft.T):
    components.append(dict(case=i,slice=title,component=name,output=k,min=y.min(),max=y.max(),abs95=np.percentile(abs(y),95),gradient95=np.percentile(norm(grad(y)),95),gradient_max=norm(grad(y)).max()))
  for kind,w in scores(m,q,v,a).items():
   if kind in ('G0','L0') and sg<0:continue
   label=kind if kind in ('G0','L0') else kind+'_'+title
   record_field(i,label,w,ref.setdefault(label,w))
save('models',meta);save('field',stats);save('parity',check);save('component_grid',components)
np.savez_compressed(out/'fields.npz',degrees=Q,**fields)
manifest('fields')
print(pd.DataFrame(stats).query('kind=="L0"')[['case','c','nrmse','angle50','jaccard','F10','lowH','lowK']].round(3).to_string(index=False))

