"""Audit the genuine enforced prefix, or the measured scientific trajectory.
Never import controller code to judge per-step identity and actual clocks.
"""
import os,sys,csv,json,hashlib,gzip
from pathlib import Path
import numpy as np
from evidence import source_for
from window_cost import read,table,out
def load(p,f):return json.loads((p/(f+'.json')).read_bytes())
def sha(v):return hashlib.sha256(np.ascontiguousarray(v,dtype='float64').tobytes()).hexdigest()
def verify(tag):
    p=source_for(tag)
    d=json.loads(gzip.open(p/'native/runtime_artifacts.json.gz','rb').read())
    w=d['wall_physics'];E=w['epoch_ns']
    front=load(p,'front');N=front['n']
    strict=front['mode']=='enforce'
    assert front['m']==20 and E==front['epoch'] and d['executor_closed']
    rec=w['command_receipts'];active=[r for r in rec if r.get('applied')]
    assert active==rec[:len(active)]
    assert len(rec)-len(active)<=1 and min([int(z.get('native_steps',0)==0) for z in rec[len(active):]] or [1])
    af=read(p,'front')
    clocks=np.load(p/'front_time.npy')
    data=np.load(p/'front.npz')['data']
    assert len(data)==len(clocks)==N
    lt=[];task=None
    if front['task'] and (p/'grid.json').exists():
        task=load(p,'grid')
        y=np.load(p/'physical.npy')
        c=np.load(p/'native_clocks.npy')
        if len(y):
            data=np.vstack((data,y[1:]))
            clocks=np.vstack((clocks,c[:len(y)-1]))
        lt=read(p,'latency')
    n=len(data)
    if strict:
        assert np.array_equal(E+250000*np.arange(n),clocks[:,0]) and (clocks[:,1]>=clocks[:,0]).all()
    assert n==sum(a['native_steps'] for a in active) and np.all(clocks[1:,1]>=clocks[:-1,2])
    assert np.isfinite(data).all() and data[:,2:7].min()>0
    exp=np.arange(n)//20
    assert np.array_equal(data[:,1],exp)
    assert np.array_equal(data[:,7:13],np.array([a['command_torque_nm'] for a in active])[exp])
    rows=[a for a in af+lt if a.get('ack_ns')];proof=[]
    assert len(rows)==len(active)-1
    assert active[0]['origin']=='offline validated support continuing into active epoch'
    for i,(r,e) in enumerate(zip(active[1:],rows),1):
        s=(i-1)*20;t=s+20
        assert r['source_step']==s and r['effect_step']==t and i==r['receipt_index']==r['session_response_receipt_index']==r['parent']+1
        a=r['staged_at_ns'];target=max(int(e['stage_step']),(a-E+249999)//250000)
        actual_q=E+target*250000-a
        assert r['source_capture_ns']==int(e['source_ns'])==w['sensor_samples'][i-1]['source_capture_ns']
        assert 0<=r['native_steps']<=20 and r['native_steps']==min(n-t,20)
        assert r['start_physics_s']==data[t-1,0]==active[i-1]['end_physics_s']
        assert r['validation_model_version'] is not None
        assert r['source_capture_ns']<=int(e.get('candidate_ns') or e['ready_ns'])<=int(e['offered_ns'])<=int(e['writer_ns'])<=a==int(e['available_ns'])
        assert clocks[t-2,2]<=int(e['writer_ns'])<=a<=int(e['restore_ns'])<=clocks[t-1,1]
        ack=int(e['ack_ns'])
        assert clocks[t-1,2]<=int(e['sampled_ns'])<=r['permit_ns']<=r['installed_ns']<=r['owner_commit_host_ns']<=ack
        if n>t:assert ack<=clocks[t,1]
        if strict:
            assert r['apply_ns']==a and target==t and r['effective_activation_ns']==E+t*250000 and 0<=actual_q==r['quantization_delay_ns']<=250000
            assert 0<r['effective_activation_ns']-r['source_capture_ns']<=100000000
        mirrored=sha(r['validation_reference_q_rad']+r['validation_reference_dq_rad_s'])
        ver=r.get('reference_version')
        if ver is not None:
            assert ver==mirrored and r['return_ns']<=ack and r['ack_ns']==ack and r['command_id']==i
            assert r['command_ready_ns']==int(e.get('candidate_ns') or e['ready_ns']) and r['attempt_ns']==int(e['writer_ns'])
            assert r['offered_ns']==int(e['offered_ns']) and r['receipt_allocated_ns']==r['receipt_allocator_attempt_ns']>=a
        proof.append(dict(id=i,native=r['native_steps'],sensor=r['source_capture_ns'],writer=a,receipt=r['installed_ns'],ack=ack,
            strict=strict,target=t,grid_match=target==t if front['mode']!='science' else None,legacy_missing=ver is None,
            verified_sha=mirrored if ver else None,Q=actual_q if strict else None))
    if proof:table(tag+'_verified',proof)
    faulty=[e for e in af+lt if e.get('fault') or e.get('error')]
    if strict and faulty:
        assert all(not e.get('ack_ns') for e in faulty) and len(faulty)<=1
        f=faulty[0]
        if f.get('port_rc')=='4':assert not f['available_ns'] and int(f['writer_ns'])>int(f.get('deadline_ns') or f['deadline'])
    item=dict(tag=tag,mode=front['mode'],commands=len(proof),native=n,last_used=active[-1]['native_steps'],
        task_ack=sum(a['target']>N for a in proof),task_native=n-N,unapplied=len(rec)-len(active),
        no_version=sum(x['legacy_missing'] for x in proof),digest=sha(data),strict_grid_count=len(proof) if strict else None,
        active_at_end=active[-1]['receipt_index'],front_failure=(front['error'] or {}).get('failure'),
        task_failure=((task or {}).get('first_failure') or {}).get('reason'),terminal=(task or {}).get('stage'),
        exception=str(d['exception'])[:120])
    print(tag,'strict',strict,n,len(proof),'no reference version',item['no_version'],item['exception'])
    return item
if __name__=='__main__':
    a=[]
    for tag in sys.argv[1:]:
        a.append(verify(tag));table('ownership',a)
