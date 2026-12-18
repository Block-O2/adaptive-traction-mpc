"""Rebuild prefixes from the diagnostic records. Only state preceding each trial is used."""
from handoff import *
def archive(lead=45):
 path=Path(f'raw/L{lead}')
 with gzip.open(path/'jobs.pkl.gz','rb') as g:J,B=pickle.load(g)
 return J,B,np.load(path/'values.npy')
def representatives(J):
 pick=lambda check:next(u.b for u in J if check(u))
 return list(dict.fromkeys([10,500,pick(lambda u:u.plan.kind=='inc'),pick(lambda u:u.plan.phase is HOLD),
  pick(lambda u:u.base.phase is HOLD and u.phase is HOLD),pick(lambda u:u.phase is RET),
  pick(lambda u:u.phase is RET and u.b>=1330),1800,pick(lambda u:u.b>=2300 and u.plan.kind=='inc'),J[-1].b]))
def cmd(a):return pred.Command(a[:6],a[6:9],a[9:12],a[12:15])
def restore(fb,F,V,k):
 # Full relevant history. CommandResponseHistory retains ~1 s. Match actual rows.
 hist=fb.history;hist.rows.clear();hist.rows.extend(q0['command_response_history']['rows'])
 h=fb.h.reference_motion_history;h.samples.clear();h.samples.extend(q0['contract']['reference_motion_history']['samples'][-8:])
 fb.pre=prior();fb.pre_s=q0['last_command_source_sample_s'];fb.pre_t=q0['last_command_receipt_physics_s']
 for i in range(max(0,k-205),k):
  a=max(0,i-1)
  fb.commit(cmd(V[i,6:21]),F[a].t,F[i].t,V[a,:6].reshape(3,2))
def prep(proc,j,F):
 z=make_job(j.idx,j.base,F[j.f.k],j.b,j.phase)
 z.evidence=j.evidence
 return z
def match(u,v):
 a=u.plan;b=v.plan
 if a.kind!=b.kind or clean(bridge.encode(a.s))!=clean(bridge.encode(b.s)):raise AssertionError('PLAN_CHANGED')
 if a.kind!='rest':
  for key1 in ['choice','input']:
   norm=lambda t:{k:y for k,y in clean(t.row[key1]).items() if k!='id'}
   assert norm(a)==norm(b)
def newrow(j,p,q,k):
 return bridge_check(j,p,q,k,p.phase==q.phase or j.evidence is not None and j.evidence<=j.f.k)
