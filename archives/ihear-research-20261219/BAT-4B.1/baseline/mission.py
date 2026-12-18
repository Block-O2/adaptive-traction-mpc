"""Reconstruct *each* native input including the two handoffs from independent
consumer clocks, actual readbacks and the native state log. No controller import.
A diagnostic run never acquires a strict clock qualification.
"""
from evidence import source_for
import json,sys,os,itertools,hashlib,gzip,csv
from pathlib import Path
import numpy as np
root=Path(os.environ['CL_RUN'])
def get(p,n):return json.loads((p/(n+'.json')).read_bytes())
def rows(p,n):
    with open(p/(n+'.csv')) as f:return list(csv.DictReader(f))
def write(p,rows):
    if not rows:return
    with open(root/(p+'.csv'),'w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        w.writeheader();w.writerows(rows)
def digest(x):return hashlib.sha256(np.ascontiguousarray(x).tobytes()).hexdigest()
def verify(tag):
    p=source_for(tag)
    with gzip.open(p/'native/runtime_artifacts.json.gz','rt') as f:d=json.load(f)
    w=d['wall_physics'];requests=d['requests'];phase=w['phase_boundaries']
    assert d['executor_closed'] and not any(d[k] for k in ('execution_failure','exception','finalization_exception'))
    assert [z['phase'] for z in phase]==['COMMISSIONING','ACTIVE_RECOVERY','TASK']
    assert all(z['duration_s']<=z['limit_s']+1e-10 for z in phase) and not w['phase_limit_violations']
    assert d['active_recovery_result']['succeeded'] and d['handoff_boundary_verification']['stationary_verified']
    assert d['active_recovery_result']['model_sequence']==351
    assert all(r['feasible'] and r['reference_continuity'] for r in d['activation_validations'])
    assert all(q['outcome']=='ACTIVATED' for q in requests)
    ident=get(p,'identifier_off');assert ident['sequence']==351 and ident['identifier']=='OFF' and not ident['fit_performed']
    E=w['epoch_ns'];front=get(p,'front');task=get(p,'grid');mode=task['mode'];m=front['m']
    N=front['n'];assert N==round(phase[-1]['start_physics_s']*4000) and not N%20
    assert E==front['epoch']==task['global_epoch']==task['epoch']-N*250000
    d0=np.load(p/'front.npz')['data'];d1=np.load(p/'physical.npy')
    u=np.vstack([d0,d1[1:]])
    c=np.vstack([np.load(p/'front_time.npy'),np.load(p/'native_clocks.npy')])
    assert u.shape[1]==37 and len(u)==len(c) and np.isfinite(u).all() and np.min(u[:,2:7])>0
    assert np.all(c[:,1]<=c[:,2]) and np.all(c[1:,1]>=c[:-1,2])
    assert d1[0,0]==d0[-1,0] and np.array_equal(d1[0,13:29],d0[-1,13:29])
    assert len(u)==task['last_step'] and len(u)%20==0 and abs(u[-1,0]-len(u)*.00025)<1e-9
    if mode!='science':
        assert np.array_equal(c[:,0],E+np.arange(len(u))*250000) and np.all(c[:,1]>=c[:,0])
    samples=w['sensor_samples'];r=w['command_receipts'];native=w['native_states_evaluation_only'];a=d['execution_attempts']
    assert len(r)==len(samples)==len(w['causal_sensor_estimates'])==len(u)//20+1==len(a)+1
    assert r[0]['applied'] and r[0]['origin']=='offline validated support continuing into active epoch'
    assert r[0]['native_steps']==m and r[-1]['native_steps']==20-m and r[-1]['cancelled_tail']==m
    assert len(native)==len(u) and all(not z['contact_pairs_evaluation_only'] for z in native)
    ids=np.maximum(0,(np.arange(len(u))-m)//20+1)
    assert np.array_equal(u[:,1],ids) and np.array_equal(ids,[z['command_id'] for z in native])
    assert np.array_equal(u[:,7:13],[z['command_torque_nm'] for z in native])
    assert np.array_equal(u[:,7:13],np.array([z['command_torque_nm'] for z in r])[ids])
    for j,name in ((1,'host_step_start_ns'),(2,'host_step_finish_ns')):
        assert np.array_equal(c[:,j],[z[name] for z in native])
    for k,x,y in [('qpos_evaluation_only',25,13),('qvel_evaluation_only',27,19)]:
        assert np.array_equal(np.c_[u[:,x:x+2],u[:,y:y+6]],[z[k] for z in native])
    assert np.array_equal(u[:,0],[z['time_s'] for z in native])
    pre=rows(p,'front');live=rows(p,'latency')
    ev=[z for z in pre if z.get('ack_ns')]+live[:-1]
    assert len(ev)==len(a)
    data=[];failures=[]
    for i,(state,l,rec,cmd,receipt,next_sample) in enumerate(zip(samples,ev,r,a,r[1:],samples[1:])):
        s=i*20;e=s+m;g=E+e*250000
        assert (receipt['parent'],receipt['source_step'],receipt['effect_step'])==(i,s,e)
        assert (receipt['receipt_index']==receipt['session_response_receipt_index']==i+1 and receipt['applied']
               and receipt['mode']=='TRACK' and receipt['native_steps']==min(20,len(u)-e))
        assert receipt['start_physics_s']==rec['end_physics_s']==u[e-1,0]
        assert cmd['mode']=='TRACK' and cmd['applied'] and np.array_equal(cmd['applied_robot_tau_nm'],receipt['command_torque_nm'])
        assert cmd['source_sample_time_s']==state['sample_time_s']==receipt['source_sample_time_s']==(u[s-1,0] if s else 0.)
        cap=int(l['source_ns']);A=int(l['available_ns']);F=int(l['ack_ns']);permit=int(l.get('authorized_ns') or l['permitted_ns'])
        assert state['source_capture_ns']==receipt['source_capture_ns']==cap
        assert cap<=state['host_materialized_ns']<=int(l['writer_ns'])<=A==receipt['staged_at_ns']
        j=int(l.get('stage_step') or e-1)
        assert s<j<e and c[j-1,2]<=int(l['writer_ns'])<=A<=int(l['restore_ns'])<=c[j,1]<=c[e-1,1]<=c[e-1,2]<=permit<=int(l['installed_ns'])<=F
        if e<len(u):assert F<=c[e,1]
        else:assert e==len(u) and not receipt['native_steps'] and receipt['cancelled_tail']==20
        if s:assert cap>=c[s-1,2]
        if m!=20:assert F<=c[s+19,2]<=next_sample['source_capture_ns']
        elif l.get('sampled_parent'):
            assert int(l['sampled_parent'])==u[e-1,1]==i
            entered=int(l['veto_source_ns'] if s>=N else l['physical_read_ns'])
            produced=int(l['veto_read_ns'] if s>=N else l['sample_end'])
            assert c[e-1,2]<=entered<=int(l['sampled_ns'])==next_sample['source_capture_ns']
            assert next_sample['host_materialized_ns']<=produced<=permit<=F
            if mode!='science':assert entered>=g
            if s<N:assert int(pre[i+1]['sampled_from'])==i and int(pre[i+1]['after_commit_ns'])>=F
        else:assert c[e-1,2]<=F<=next_sample['source_capture_ns']
        if s>=N:
            assert cap<=int(l['candidate_ns'])<=A and c[e-1,2]<=int(l['veto_source_ns'])<=permit
            if mode!='science':assert g<=int(l['veto_source_ns'])
        ok=None;Q=None
        if mode!='science':
            assert cap>=E+s*250000
            target=max(j,(A-E+249999)//250000)
            Q=int(E+target*250000-A);ok=target==e and 0<=Q<=250000
            assert int(l.get('availability_step') or l['target'])==target
            if not ok:failures.append(i)
            if mode=='enforce':assert ok and receipt['effective_activation_ns']==g
        data.append(dict(idx=i+1,source=s,start=e,last=e+receipt['native_steps']-1,stage=l.get('stage') or l['phase'],
            acquired=cap,stage_step=j,writer=A,old_last_done=int(c[e-1,2]),permit=permit,installed=int(l['installed_ns']),ack=F,new_first=int(c[e,1]) if e<len(c) else None,
            next_acquisition=next_sample['source_capture_ns'],Q_ns=Q,grid_hit=ok,
            slop_before_ack_ns=(g-F if mode!='science' else None)))
    write(tag+'_ownership',data)
    print(tag,'native',len(u),'steps',len(a),'commands',len(failures),'A-misses')
    return dict(tag=tag,mode=mode,start=N,native=len(u),commands=len(a),applied_including_support=len(r),
           early_writer_errors=len(failures) if mode!='science' else None,task_ticks=len(live)-1,
           first_A_miss=failures[0] if failures else None,pre_grid_ack=sum(r['ack']<=E+r['start']*250000 for r in data) if mode!='science' else None,
           active_recovery_s=phase[1]['duration_s'],duration=u[-1,0],full_native_digest=digest(u),torque_digest=digest(u[:,7:13]),
           q_digest=digest(u[:,13:29]),minimum_shank_mm=np.min(u[:,3])*1000,maximum_force=max(np.linalg.norm(u[:,31:34],axis=1)),
           actuator_readback_match=len(ids),phase_boundary_ownership=True,qualification=False)
if __name__=='__main__':
    write('missions',[verify(tag) for tag in sys.argv[1:]])
