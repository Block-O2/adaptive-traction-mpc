from core import *
from functools import lru_cache
H,phys,names=archive()
records=[];skipped=[];diag=[]
nodes,weights=np.polynomial.legendre.leggauss(5);nodes=(1+nodes)/2;weights=weights/2
def jets(r):
 return np.array([r[k] for k in ['reference_q_rad','reference_dq_rad_s','reference_ddq_rad_s2']])
def observe(r,m):
 x=np.array(r['estimated_state']);a=np.array(r['observed_acceleration_rad_s2'])
 return np.r_[r['measured_force_n'],r['measured_moment_nm']]-scalar(m,x[:2],x[2:],a)
def forecast(m,r,j,h):
 q,v,a=jets(r);t=nodes[:,None]*h
 jets1=(q+v*t+a*t**2/2+j*t**3/6,v+a*t+j*t**2/2,a+j*t)
 pred=scores(m,*jets1);pred['M0']=pred['Full']+observe(r,m)
 return {k:weights@fm(w) for k,w in pred.items()}
def mean(y):return np.trapezoid(y,axis=0)/(len(y)-1)
def score(family,group,root,case,arm,d,windows,phase,pred=None,ref=None,source=None):
 assert np.max(abs(np.diff(d[:,0])-.00025))<1e-10
 m=model(H[case]);q,v,a=d[:,7:9],d[:,9:11],d[:,11:13]
 Y={'native':d[:,1:7],**scores(m,q,v,a)}
 # Keep post-hoc scores on writer references separate from first-action forecasts
 if ref is not None:
  rq,rv,ra=np.asarray(ref).transpose(1,0,2)
  refs=scores(m,rq,rv,ra)
 for h in windows:
  n=h*4
  assert len(d)>=n+1
  x=d[:n+1]
  sha=hasharr(np.round(x[:,1:13],10))
  row=dict(family=family,group=group,root=root,case=case,arm=arm,phase=phase,ms=h,response=sha,path=str(source),hip_deg=np.degrees(q[n,0]-q[0,0]),knee_deg=np.degrees(q[n,1]-q[0,1]),hip_v=v[n,0],knee_v=v[n,1],a_rms=np.sqrt(mean(norm(a[:n+1])**2)),jerk_rms=np.sqrt(np.mean(norm(np.diff(a[:n+1],axis=0)/.00025)**2)),rate_rms=np.sqrt(np.mean(norm(np.diff(x[:,1:4],axis=0)/.00025)**2)))
  for name,y in Y.items():row[name],row[name+'_M']=mean(fm(y[:n+1]))
  if pred and h==windows[0]:
   for k,z in pred.items():row['decision_'+k],row['decision_'+k+'_M']=z
  if ref is not None and len(ref)>=h//5:
   for k,z in refs.items():row['issued_'+k],row['issued_'+k+'_M']=fm(z[:h//5]).mean(0)
  records.append(row)
def protect(p,fn):
 try:fn()
 except Exception as ex:
  import traceback
  if len(skipped)<6:traceback.print_exc(limit=3)
  skipped.append(dict(path=str(p),reason=repr(ex)))
@lru_cache(None)
def donor(p):
 setup=read(p/'setup.json');i='S'+str(setup['args']['case'])
 assert not setup['args'].get('on')
 assert mid(read(p/'belief.json'))==mid(H[i])
 result=read(p/'D_RESULT.json')
 assert not result.get('model_updates_TASK',0)
 trace=read(p/'D_TRACE.json')
 return i,trace,np.array([r['time_s'] for r in trace])
def p5(row):
 p=path(row.file);d=load(p)['dense'];r=read(p.parent/'result.json')
 parent=p.parents[1]
 assert r['identity']==read(parent/'identity.json')
 assert hasharr(load(parent/'integration_state.npy'))==r['identity']['physics_hash']==row.physics_hash
 assert len(d)==2001 and r['status']=='WINDOW_COMPLETE'
 writes=r['writes'];assert len(writes)==100 and all(z['applied'] and z['steps']==20 for z in writes)
 assert np.array_equal(d[1:,13],np.repeat([z['id'] for z in writes],20))
 i,trace,t=donor(S/'runs'/row.donor)
 k=np.argmin(abs(t-d[0,0]));z=trace[k]
 assert abs(t[k]-d[0,0])<1e-8
 assert np.max(abs(np.r_[z['measured_force_n'],z['measured_moment_nm']]-d[0,1:7]))<1e-7
 assert np.allclose(z['estimated_state'],r['identity']['observed'],atol=1e-10,rtol=0)
 q,v,a=jets(z);j=np.array(r['j'])
 ref=np.array([[w['q'],w['v']] for w in writes])
 at=np.arange(10)[:,None]*.005
 err=max(abs(ref[:10,0]-(q+v*at+a*at**2/2+j*at**3/6)).max(),abs(ref[:10,1]-(v+a*at+j*at**2/2)).max())
 assert err<1e-8,err
 pred=forecast(model(H[i]),z,j,.05)
 # all subsequent references are known only after execution
 ar=np.gradient(ref[:,1],.005,axis=0,edge_order=2)
 ref=np.concatenate([ref,ar[:,None]],axis=1)
 diag.append(dict(path=str(p),jet_max=err,source='P5',M2_native=r.get('pred')))
 score(row.family,row.donor+'/'+row.state,row.physics_hash,i,row.variant,d,[50,100,250,500],row.phase,pred,ref,p)
def p2(case,tag,p):
 s=read(p/'snapshot.json')['identity'];r=read(p/'run.json')
 assert not r.get('model_updates_TASK') and not r.get('identifier_residual_updates_TASK')
 assert r['status'] in ('MATCHED_WINDOW_COMPLETE','COMPLETE')
 d=load(p/'dense.npy')[:161];rr=read(p/'response.json')[:9]
 assert np.array_equal(d[1:,13],np.repeat([z['receipt']['receipt_index'] for z in rr[1:]],20))
 assert np.array_equal(d[::20,7:9],np.array([z['truth'][:2] for z in rr]))
 x=read(p/'selected.json')
 pred={'M0':[x['predictions']['0.04'],np.nan]}
 ref=np.array([z['ref'] for z in rr]);m=model(H['S0'])
 # P2 saved first-interval planned samples. Use 5 ms trapezoids for non-M0 estimates.
 for kind,w in scores(m,*ref.transpose(1,0,2)).items():pred[kind]=mean(fm(w))
 score('P2',case,s['integration'],'S0',tag,d,[40],s['phase'],pred,ref,p)
 diag.append(dict(path=str(p),source='P2',history=s['history'],owner=s['owner'],integration=s['integration'],case=case))
def p3(group,p,k,family):
 tr=read(p/'D_TRACE.json');r=tr[k]
 d=load(p/'dense.npy');o=read(p/'D_NATIVE_OWNERSHIP.json')
 assert not read(p/'D_RESULT.json').get('model_updates_TASK')
 dec=next(z for z in read(p/'D_DECISIONS.json') if abs(z['epoch']-r['time_s'])<1e-9)
 prefix=key([hasharr(d[:20*k+1]),[(z['digest'],z['receipt_object']['command_torque_nm']) for z in o[:k]]])
 assert all(z['digest']==dec['digest'] for z in o[k:k+8]) and len(o)>=k+8
 i='S'+str(read(p/'setup.json')['args']['case'])
 if (p/'belief.json').exists():h=read(p/'belief.json')
 else:
  assert i=='S0' and p.name.startswith('initial_')
  h=read(W.parent/'force_mechanism_waypoint_v3/key_traces/historical_B/summary.json')['commissioning']['handoff_belief']
  hand=read(p/'D_HANDOFF.json')
  assert np.array_equal(hand['beta'],h['beta']) and hand['belief_sequence']==h['sequence']
  assert np.max(abs(observe(r,model(h))-dec['residual_measurement']['residual']))<1e-8
 assert mid(H[i])==mid(h)
 m=model(h);pred=forecast(m,r,np.array(dec['j']),.04)
 if dec.get('model')=='M0':assert abs(dec['pred']-pred['M0'][0])<1e-7
 windows=[40] if family=='P3' else [40,100,120]
 ref=[jets(z) for z in tr[k:k+windows[-1]//5]]
 score(family,group,prefix,i,p.name,d[k*20:k*20+windows[-1]*4+1],windows,r['phase'],pred,ref,p)
old=read(P(2)/'fork_design.json');plan=read(P('2_1')/'plan.json')
for case,z in plan.items():
 arms={k:P(2)/'physical'/v for k,v in old.get(case,{}).items() if k!='repeat'}
 for tag in sorted(set(z['roles'].values())-arms.keys()):arms[tag]=P('2_1')/'physical'/(case+'_'+tag)
 for tag,p in arms.items():protect(p,lambda:p2(case,tag,p))
for g,r in read(P(3)/'rank_fork.json').items():
 for z in r['arms']:
  p=P(3)/'runs'/z['tag'];protect(p,lambda:p3(g,p,r['writer_tick'],'P3'))
for sub in ['fork','gain']:
 for p in sorted((P('3_1')/sub/'runs').iterdir()):
  k=int(p.name.split('_')[-1]);protect(p,lambda:p3(sub+str(k),p,k,'P31'))
print('early',len(records),len(skipped))
for r in table('Pilot5_forks').itertuples():
 if r.n!=2001:skipped.append(dict(path=r.file,reason='initial node only'));continue
 protect(r.file,lambda:p5(r))
df=pd.DataFrame(records)
save('fork_windows',df);save('fork_checks',diag);save('fork_exclusions',skipped)
manifest('forks')
print(df.groupby(['family','ms']).agg({'response':'size','root':'nunique'}),len(skipped))
print(df.groupby(['family','group']).root.nunique().value_counts())

