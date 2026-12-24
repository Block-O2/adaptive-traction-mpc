from core import *
H,phys,names=archive()
ids={mid(h):i for i,h in reversed(list(H.items()))}
pairs=table('matched_pairs').query('phase=="TASK"')
phases=['OUTBOUND','HOLD','RETURN']
raw=[];motion=[];parts=[];info=[];diff=[];omitted=[];cache={};pool={};links=[]
audit=pd.concat([table('phase_win'),table('phase_linux')])
aud={str(path(r.run)):r for r in audit[audit.phase=='TASK'].itertuples()}
for name in ['H150_pairs','Pilot5_matrix']:
 a=table(name);a.to_csv(out/(name+'_inherited.csv'),index=False)
for r in pairs.itertuples():
 if r.label.startswith(('B16','D v4','D5-U','H150','B19','P3','P5 fixed','P5 shared','P5 improved','P5 B comparison fixed','P5 B comparison shared','P5 B comparison improved')):
  links.append((r.label,path(r.base),path(r.arm)))
links.append(('P4 nominal',P(4)/'controller/runs/paired_c2',P(4)/'controller/runs/off0'))
def getrun(p):
 if p in cache:return cache[p]
 isd=(p/'D_TRACE.json').exists()
 obs=None
 if isd:
  r=read(p/'D_RESULT.json');status=r['status'];assert r.get('model_updates_TASK',0)==0 and r.get('identifier_residual_updates_TASK',0)==0
  hand=read(p/'D_HANDOFF.json')
  if (p/'belief.json').exists():
   h=read(p/'belief.json');setup=read(p/'setup.json');assert not setup['args'].get('on')
   assert mid(h)==mid(H['S'+str(setup['args']['case'])]),p
  else:
   assert 'stage1' in str(p)
   h=read(W.parent/'force_mechanism_waypoint_v3/key_traces/historical_B/summary.json')['commissioning']['handoff_belief']
  assert np.array_equal(hand['beta'],h['beta']) and hand['belief_sequence']==h['sequence']
  tr=read(p/'D_TRACE.json')
  get=lambda k:np.array([r[k] for r in tr])
  t=get('time_s');phase=get('phase');x=get('evaluation_only_human_state');e=get('estimated_state')
  w=np.c_[get('measured_force_n'),get('measured_moment_nm')]
  rq=get('reference_q_rad');rv=get('reference_dq_rad_s');ra=get('reference_ddq_rad_s2')
  obs=get('observed_acceleration_rad_s2')
  assert abs(tr[0]['task_elapsed_s'])<1e-7
  gap=get('clearance_m')
 else:
  a=p if (p/'trace.npz').exists() else p/'native'
  summ=read(a/'summary.json');status=summ['status'];h=summ['commissioning']['handoff_belief']
  z=load(a/'trace.npz');mask=z['stage']=='TASK'
  def get(k):
   arr=z[k]
   if len(arr)==len(mask):return arr[mask]
   assert len(arr)==int(mask.sum()),(k,arr.shape)
   return arr
  t=get('time_s');phase=get('task_phase');x=get('evaluation_only_human_state_rad_rad_s');e=get('estimated_human_state_rad_rad_s')
  w=np.c_[get('physical_cuff_force_world_n'),get('physical_cuff_moment_world_nm')]
  rq=get('reference_q_rad');rv=get('reference_dq_rad_s');ra=get('reference_ddq_rad_s2') if 'reference_ddq_rad_s2' in z else None
  gap=get('session_shank_clearance_m') if 'session_shank_clearance_m' in z else np.full(len(t),np.nan)
  assert len(np.unique(get('belief_sequence')))==1 and np.allclose(get('task_beta'),h['beta'],rtol=0,atol=1e-10),(p,np.unique(get('belief_sequence')))
  assert np.allclose(get('task_residual_weights_nm'),h['state_residual_weights_nm'],rtol=0,atol=1e-10)
 assert status=='COMPLETE' and (np.diff(t)>=0).all()
 keep=np.r_[np.diff(t)>0,True]
 t,phase,x,e,w,rq,rv,gap=[a[keep] for a in (t,phase,x,e,w,rq,rv,gap)]
 assert list(dict.fromkeys(phase[:-1]))==phases
 dr=lambda y:np.gradient(y,t,axis=0,edge_order=2)
 ra_source='logged' if ra is not None and np.isfinite(ra[keep]).all() else 'dv_dt'
 ra=ra[keep] if ra_source=='logged' else dr(rv)
 dt=np.diff(t);q=x[:,:2];v=x[:,2:4];a=dr(v);j=dr(a);force_rate=norm(np.diff(w[:,:3],axis=0))/dt
 im=mid(h);who=ids[im];m=model(h)
 sha=hasharr(np.round(np.c_[t-t[0],x,w,rq,rv,ra],8))
 idx=pool.setdefault((im,sha),len(pool))
 meta=dict(id=idx,case=who,model=im,response=sha,path=str(p),ref_a=ra_source,source='D_TRACE' if isd else 'trace.npz',original_score=getattr(aud.get(str(p)),'score_pass',None),failures=getattr(aud.get(str(p)),'failed_checks',None))
 cache[p]=(idx,who)
 info.append(meta)
 if sum(r['id']==idx for r in info)>1:return cache[p]
 Y={'native':w}
 for k,z1 in scores(m,q,v,a).items():Y['actual_'+k]=z1
 for k,z1 in scores(m,rq,rv,ra).items():Y['issued_'+k]=z1
 if obs is not None and obs.dtype!=object and np.isfinite(obs[keep]).all():
  # Diagnostic at the service left node only. Never an open-loop forecast.
  Y['refresh_M0']=Y['issued_Full']+(w-src.wrench_batch(m,e[:,:2],e[:,2:],obs[keep]))
 meas=fm(w)
 eh=np.c_[-np.sin(q[:,0]),np.zeros(len(t)),np.cos(q[:,0])]
 proj=(w[:,:3]*eh).sum(1)
 lateral=norm(w[:,:3]-proj[:,None]*eh)
 ideal=(Y['actual_Full'][:,:3]*eh).sum(1)
 for phase0 in phases+['MOVE','TASK']:
  ix=np.flatnonzero((phase[:-1]==phase0) if phase0 in phases else (phase[:-1]!='HOLD' if phase0=='MOVE' else np.ones(len(dt),bool)))
  d=dt[ix];T=sum(d);base=dict(id=idx,case=who,phase=phase0,T=T)
  avg=lambda y:np.average(y[ix],axis=0,weights=d)
  mot=dict(**base,rate_rms=np.sqrt(avg(force_rate**2)),rate_peak=force_rate[ix].max(),min_clearance=np.min(gap[ix]))
  mot.update(orthogonal_mean=avg(lateral),orthogonal_p95=np.percentile(lateral[ix],95),
             projection_mae=avg(abs(proj-ideal)),excess_mean=avg(meas[:,0]-abs(proj)),
             projected_mean=avg(abs(proj)),min_signed_model=ideal[ix].min())
  for label,y in [('v',v),('a',a),('jerk',j),('track_deg',np.degrees(q-rq)),('estimated_deg',np.degrees(e[:,:2]-rq))]:
   for axis,rms,peak in zip(['hip','knee'],np.sqrt(avg(y*y)),np.max(abs(y[ix]),axis=0)):
    mot[label+'_rms_'+axis]=rms;mot[label+'_peak_'+axis]=peak
  motion.append(mot)
  for label,y in Y.items():
   pred=fm(y);u=avg(pred);err=pred-meas;mae=avg(abs(err));rmse=np.sqrt(avg(err**2));peak=pred[ix].max(0)
   assert np.isfinite(u).all(),(p,label)
   recordrow=dict(**base,channel=label)
   for ii,n in enumerate('FM'):
    recordrow.update({n:u[ii],'J'+n:u[ii]*T,'peak'+n:peak[ii],'bias'+n:avg(err)[ii],'mae'+n:mae[ii],'rmse'+n:rmse[ii],'Jerr'+n:avg(err)[ii]*T,'vector_mae'+n:avg(norm(y[:,3*ii:3*ii+3]-w[:,3*ii:3*ii+3]))})
   if label=='native' and phase0=='TASK' and str(p) in aud:
    meta['audit_diff']=recordrow['JF']-aud[str(p)].JF
    assert abs(meta['audit_diff'])<1e-6
   raw.append(recordrow)
 # Distribution and local derivatives of signed projected force and moment
 def contrib(q1,v1,a1):return {k:project(m,q1,b) for k,b in pieces(m,q1,v1,a1).items()}
 cc=contrib(q,v,a);gs={};eps=1e-6
 for i,lab in enumerate(['q','v','a']):
  for b in np.eye(2)*eps:
   u=[q,v,a];y=u.copy();y[i]=u[i]+b;plus=contrib(*y);y[i]=u[i]-b;minus=contrib(*y)
   for k in cc:gs[k,lab]=gs.get((k,lab),0)+((plus[k]-minus[k])/(2*eps))**2
 for k,z in cc.items():
  for l,n in enumerate('FM'):
   r=dict(id=idx,case=who,component=k,output=n,min=z[:,l].min(),max=z[:,l].max(),rms=np.sqrt(avg(z[:,l]**2)),abs95=np.percentile(abs(z[:,l]),95),absmean=avg(abs(z[:,l])))
   for lab in 'qva':r['grad_'+lab+'_95']=np.percentile(np.sqrt(gs[k,lab][:,l]),95)
   parts.append(r)
 if p==S/'runs/sci_fixed_C3_0':np.savez(out/'bench_input.npz',q=q,v=v,a=a,w=w)
 return cache[p]
for tag,p,b in links:
 try:
  if tag.startswith('H150'):
   gate=read(W/(tag.split()[1]+'_PAIR_GATE.json'));assert len(set(gate['hashes'].values()))==1
  ia,ca=getrun(p);ib,cb=getrun(b)
  assert ca==cb,(p,b,ca,cb)
  diff.append(dict(label=tag,case=ca,base=ia,arm=ib))
 except Exception as exc:
  import traceback
  traceback.print_exc(limit=2)
  omitted.append(dict(label=tag,reason=repr(exc)))
save('runs',info);save('phase',raw);save('motion',motion);save('components',parts);save('links',diff)
save('task_exceptions',pd.DataFrame(omitted,columns=['label','reason']));manifest('tasks')
assert not omitted
print(len(links),len(diff),len(pool),len(info))

