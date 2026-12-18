"""Frozen scorer plus per-element comparison with the real, archived trajectory."""
import os,sys,json,csv,gzip,hashlib
from pathlib import Path
import numpy as np
from storage import R
B=Path(__file__).resolve().parents[1]
PREV=B.parent/'BAT-4B.1'
V=PREV/'archive/oracle'
sys.path.insert(0,str(PREV/'tools'))
from freeze import sha
os.chdir(B)
if (B/'archive/oracle/ca1/physical.npy').is_file():V=B/'archive/oracle'
sys.path.insert(0,str(PREV/'baseline'))
def get(p,n):return json.loads((p/n).read_bytes())
def rows(p,n):
 with (p/n).open(newline='') as f:return list(csv.DictReader(f))
def eq(name,a,b):
 x,y=np.asarray(a),np.asarray(b)
 exact=x.shape==y.shape and x.dtype==y.dtype and x.tobytes()==y.tobytes()
 diff=float(np.max(np.abs(x.astype(float)-y.astype(float)))) if x.shape==y.shape and x.dtype.kind in 'bifu' else None
 return dict(field=name,elements=int(x.size),bitwise=exact,max_error=diff)
def verify(t):
 p=R/t
 mode=(p/'arguments').read_text().split()[7]
 original=V/'ca1'
 assert (p/'exit').read_text().strip()=='0'
 for name in ['native_watch.cpp','compiled_span.cpp']:
  ref=(original if mode=='science' else V/'ca1d')/name
  if name=='compiled_span.cpp' and (p/'arguments').read_text().split()[0]!='final':
   body=(B/(p/'arguments').read_text().split()[0]/'lane.cpp').read_text()
   if mode=='science':body=body.replace('// Optional in the private frozen simulation.', '#define CHECK_REUSE\n// Optional in the private frozen simulation.')
   assert (p/name).read_text()==body
  else:assert sha(p/name)==sha(ref)
 assert get(p,'identifier_off.json')['sequence']==351 if (p/'identifier_off.json').exists() else mode=='enforce'
 if mode=='enforce' and get(p,'shutdown.json')['first']:
  f=get(p,'front.json')
  g=get(p,'grid.json') if (p/'grid.json').exists() else None
  print(t,f.get('error'),f['n'],g and g.get('first_failure'))
  return
 assert get(p,'D_RESULT.json')['status']=='COMPLETE'
 dest=B/'checks'/t;dest.mkdir(exist_ok=True)
 checks=[]
 for name,k in [('front.npz','data'),('physical.npy',None)]:
  def f(root):
   v=np.load(root/name)
   return v[k] if k else v
  x,y=f(p),f(original)
  checks.append(eq(name,x,y))
  for label,start,end in [('owner',1,2),('clearance',2,7),('actuator',7,13),('robot',13,25),('human',25,31),('force_moment',31,37)]:
   if end<=x.shape[1]:checks.append(eq(name+'_'+label,x[:,start:end],y[:,start:end]))
 for name in ['D_EVENTS.json','D_RESULT.json','options.json','limits.json','identifier_off.json']:
  checks.append(dict(field=name,elements=1,bitwise=(p/name).read_bytes()==(original/name).read_bytes()))
 a,b=(get(z,'receipts.json') for z in (p,original))
 for k in ('q_ref_rad','dq_ref_rad_s','stage1g_reference_acceleration_rad_s2','command_torque_nm','selected_command_force_total_n','selected_command_moment_total_nm','validation_state','task_phase','native_steps','parent','reference_version'):
  checks.append(eq(k,[r[k] for r in a[1:]],[r[k] for r in b[1:]]))
 tr,tb=(get(z,'D_TRACE.json') for z in (p,original))
 for key in ('estimated_state','reference_q_rad','reference_dq_rad_s','reference_ddq_rad_s2','phase','time_s'):
  checks.append(eq('trace_'+key,[s[key] for s in tr],[s[key] for s in tb]))
 for key in ('k','kind','phase','source','origin','digest'):
  checks.append(eq('plans_'+key,*[[s[key] for s in rows(z,'plans.csv')] for z in (p,original)]))
 def ledger(z):
  with gzip.open(z/'native/runtime_artifacts.json.gz','rt') as h:q=json.load(h)
  assert q['executor_closed']
  return [r for r in q['wall_physics']['command_receipts'] if r.get('applied')]
 l,l0=ledger(p),ledger(original)
 f=np.vstack([np.load(p/'front.npz')['data'],np.load(p/'physical.npy')[1:]])
 idx=f[:,1].astype(int)
 assert len(l)==4443 and len(idx)==88840 and np.array_equal(idx,np.arange(len(f))//20)
 assert np.array_equal(np.bincount(idx,minlength=len(l)),[x['native_steps'] for x in l])
 assert np.array_equal(f[:,7:13],np.array([x['command_torque_nm'] for x in l])[idx])
 for key in ('command_torque_nm','validation_reference_q_rad','validation_reference_dq_rad_s','validation_state','validation_model_version'):
  checks.append(eq('session_'+key,*[[r[key] for r in ll[1:]] for ll in (l,l0)]))
 clocks=np.vstack([np.load(p/n) for n in ('front_time.npy','native_clocks.npy')])
 assert (np.array([0]+[r['ack_ns'] for r in l[1:]])[idx]<=clocks[:,1]).all()
 for i,r in enumerate(l[1:],1):
  assert r['parent']==i-1 and r['receipt_index']==i
  assert r['reference_version']==hashlib.sha256(np.asarray(r['validation_reference_q_rad']+r['validation_reference_dq_rad_s'],'<f8').tobytes()).hexdigest()
 mismatch=[z['field'] for z in checks if not z['bitwise']]
 (dest/'identity.json').write_text(json.dumps(dict(comparisons=checks,mismatch=mismatch,total_steps=len(f),session_sha=hashlib.sha256(f.tobytes()).hexdigest()),indent=1))
 print(t,'identical',len(checks)-len(mismatch),len(checks),'mismatch',mismatch)
 assert not mismatch
 if mode=='science':
  os.environ['CL_RUN']=str(B/'checks')
  import evaluate as offline
  offline.source_for=lambda key:R/key
  if t=='e01':
   dest=B/'checks/e01_recheck';dest.mkdir(exist_ok=True)
  offline.root=dest
  if not (dest/t).exists():offline.verify(t)
  r=get(dest/t,'scoring/score.json')
  assert r['pass'] and len(r['conditions'])==18 and all(r['conditions'].values())
  a=get(dest/t,'evaluator.json');z=get(V/'eca1/ca1','evaluator.json')
  assert all(a[k]==z[k] for k in ('sha256','sha256_adapter'))
  print(t,'ORIGINAL SCORE',sum(r['conditions'].values()),r['maximum_plan_activation_age_ms'])
if __name__=='__main__':
 for t in sys.argv[1:]:verify(t)
