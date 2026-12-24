"""Close the chain from fitted measurements to check, lease, torque, ACK and execution."""
from matrix import *
import numpy as np,sys,os
from continuous import snapshot
from mechanics import mass
from concurrent.futures import ProcessPoolExecutor
def verify(task):
    label,name=task
    d=Path('runs',label,name)
    s=read(d/'switches.json')
    rec=read(d/'audited.json')['row']
    src=read(d/'shadow/events.json')
    assert src['errors']==0
    with np.load(d/'shadow/stream.npz') as f:
        frames=f['samples'];seq=f['active'];ns=f['ns']
    c=read(d/'receipts.json')
    fast=read(d/'prewrite.json')
    pred=np.load(d/'prediction.npz')['data']
    x=np.load(d/'physical.npy',mmap_mode='r')
    plans=list(csv.DictReader((d/'plans.csv').open()))
    pids={int(r['idx']):r for r in plans}
    n=len(c)-1
    assert len(seq)==len(c)==len(frames)==src['frames']==n+1 and len(fast)==n
    m=snapshot(read(d/'static.json')['model'])
    changes=s['commits']
    use=s['consumption']
    v=np.ones(n+1,dtype=int)
    rows=[]
    for j,a in enumerate(changes):
        k=a['k'];version=a['new']
        assert int(v[k])==a['prev'] and version==v[k]+1==j+2 and a['begin']==(201+k)*20 and a['end']==a['old_end']
        assert a['ack']==201+k and a['offer']<=k and a['offer']+135>=k
        assert any(y[0]==a['offer'] and y[1]==version and np.allclose(y[2:6],a['H'],rtol=0,atol=1e-14)
                   and y[6:]==a['beta'] for y in src['offers'])
        v[k+1:]=version
        assert c[k+1]['lease_id']==a['request'] and c[k+1]['lease_sha']==a['digest'] and c[k+1]['command_torque_nm']==a['preview']
        follow=[q for q in use if q['seq']==version]
        for q in follow:
            z=pids[q['idx']]
            assert int(z['worker'])==q['worker'] and z['digest']==q['digest'] and int(z['k'])==q['k'] and q['source']>=k
            assert a['key']==q['key'] and a['mapper']==q['mapper'] and c[q['k']+1]['lease_sha']==q['digest']
        for b in a['feedback']:
            l=b['k']
            want=mass(np.array([b['state'][:2]]),np.array(a['beta']))[0]
            np.testing.assert_allclose(b['mass'],want,atol=1e-12,rtol=0)
            assert l>=k and b['seq']==version and b['tau']==c[l+1]['command_torque_nm']==fast[l]['torque']
            assert c[l+1]['lease_id']==b['owner'] and c[l+1]['lease_sha']==b['digest']
            np.testing.assert_array_equal(pred[l,0,4:6],b['pred'])
            assert b['state']==c[l+1]['validation_state']
        fx=c[k+1]
        assert np.array_equal(x[k*20+21:k*20+41,7:13],np.tile(fx['command_torque_nm'],(20,1)))
        rows.append(dict(label=label,run=name,k=k,version=version,offer=a['offer'],key=a['key'],mapper=a['mapper'],
            request=a['request'],digest=a['digest'],expires=a['end'],receipt=fx['receipt_index'],
            permit_ns=fx['permit_ns'],installed_ns=fx['installed_ns'],ack_ns=fx['ack_ns'],native_steps=fx['native_steps'],
            feedback=len(a['feedback']),planner=len(follow),first_new_plan=follow[0]['k'] if follow else None,
            worker=follow[0]['worker'] if follow else None,matched=True))
    np.testing.assert_array_equal(seq,v)
    for i,r in enumerate(c[1:]):
        assert r['model_version']==v[i+1] and r['validation_model_version']=='belief_'+str(v[i+1])
        assert r['parent']==i+201 and r['receipt_index']==i+202 and r['effect_step']==20*(i+202)
        assert r['permit_ns']<=r['installed_ns']<=r['ack_ns'] and r['applied']
        assert fast[i]['written'] and fast[i]['torque']==r['command_torque_nm'] and fast[i]['predecessor']==r['parent']
        assert r['lease_sha']==r['stage1g_reference_schedule_digest']
    np.savez_compressed(Path('records',label,name+'_chain.npz'),version=v,owner=[r.get('lease_id',-1) for r in c],
        accel=np.array([r['predicted_a'] for r in fast]),state=np.array([r['validation_state'] for r in c]))
    return dict(label=label,run=name,frames=n,versions=len(changes)+1,observations=src['frames'],solves=src['solves'],
         offers=len(src['offers']),used=len(changes),new_plans=len(use),predictions=rec['cpp'],executed=sum(v[1:-1]>1)*20,
         missed=sum(t['reason']=='STALE_PREPARATION' for t in s['trials']),
         rollbacks=sum('ROLLBACK' in t['reason'] for t in s['trials']),
         id_ms99=np.percentile(ns[:,1],99)*1e-6,queue_ms99=np.percentile(ns[:,0],99)*1e-6,verified=True),rows
if __name__=='__main__':
    label=sys.argv[1]
    jobs=[(label,d.name) for d in sorted(Path('runs',label).iterdir()) if (d/'audited.json').exists() and read(d/'audited.json')['row']['complete']]
    with ProcessPoolExecutor(4) as pool:result=list(pool.map(verify,jobs))
    chains=[x for a,r in result for x in r]
    csvsave('tables/'+label+'_proof.csv',[a for a,r in result])
    if chains:csvsave('tables/'+label+'_chain.csv',chains)
    print(len(result),'audits',len(chains),'changes')
