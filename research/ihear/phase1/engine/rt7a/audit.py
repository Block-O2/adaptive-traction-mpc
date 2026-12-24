"""Offline extraction, strict source and closed-loop checks. No controller execution."""
import sys, json, csv, gzip, hashlib
from pathlib import Path
from collections import Counter
import numpy as np
import extract
from types import SimpleNamespace
freeze=SimpleNamespace(X=Path('../iHEAR-XH5'))
from matrix import csvsave, read, digest
from capture import check_plant, column, rows, metrics
from continuous import snapshot
from mechanics import mass,torque
from diagnostics import sensor_static
from reliability import E
X=freeze.X
PEOPLE=['P0'+str(i) for i in range(5)]
NAMES=['Standard','Light','Heavy','Short','Long']
ARMS=['B16','RT7a']
truth={r['person']:r for r in read(X/'tables/truth.json')}
def directory(p,a):
    return Path('runs',f'compute_{p}_B16') if a=='B16' else Path('runs/D2','s'+p)
def file(p,a):
    return Path('replay',f'{p}_{a}.npz')
def table(name,records):
    if records:csvsave('tables/'+name+'.csv',records)
def unpack_np(d,k):
    file=d/k
    if file.exists():return np.load(file)
    with gzip.open(str(file)+'.gz','rb') as g:return np.load(g)
def get_json(d,k):
    f=d/(k+'.json')
    if f.exists():return read(f)
    with gzip.open(str(f)+'.gz','rt',encoding='utf-8') as g:return json.load(g)
def clock_stats(v,prefix):
    return {prefix+'_'+k+'_ms':x for k,x in zip(('mean','p50','p95','p99','max'),[v.mean(),*np.percentile(v,[50,95,99,100])])}
def baseline(p):
    d=directory(p,'B16')
    result=read(d/'result.json')
    v=read('scores/'+d.name+'.json')
    hist=read(X/'scores'/('science_'+p+'_B16'+('_v2' if p=='P00' else '')+'.json'))
    assert result['status']=='COMPLETE' and v['valid'] and all(v['checks'].values())
    assert v['hashes']==hist['hashes'] and len(v['hashes'])==8
    if not file(p,'B16').exists():extract.get(p,'B16',d)
    with np.load(file(p,'B16')) as z:
        n=len(z['time_s'])-1
        assert n==len(z['ctrl']) and v['counts']['native']==(len(z['stage'])-1-list(z['stage']).index('OUTBOUND'))*20
        h=v['hashes'];m=v['counts']['native']
        assert h['native_state']==hashlib.sha256(np.c_[z['qpos'][-m:],z['qvel'][-m:]].tobytes()).hexdigest()
        assert h['native_cmd']==hashlib.sha256(z['ctrl'][-m:].tobytes()).hexdigest()
    identity=read(d/'id.json')
    assert identity['fit_sha']==identity['end_sha'] and identity['unchanged'] and not identity['task_update']
    assert identity['model_sha']==identity['contract_model_sha']==identity['active_model_sha']
    assert not identity['belief']['deployable_truth_consumed']
    log=np.load(d/'native/trace.npz')
    assert np.all(log['task_beta']==identity['belief']['beta'])
    assert np.all(log['task_residual_weights_nm']==identity['belief']['state_residual_weights_nm'])
    assert len(log['task_beta'])==m//20+1
    assert result['runtime']=='091e839bf4a5496c65c66cdb6e3ded33dc99f10ce9edaba7cf8da4b9937079ee'
    for key in ['prior_sha','measuring','estimator_source']:assert identity[key]==read(directory('P00','B16')/'id.json')[key]
    t=np.load(d/'compute.npy')
    assert t[-1,0]==n and np.all(np.diff(t[-m//20-1:,0])==20)
    delta=np.diff(t[-m//20-1:,1:3],axis=0)*1e-6
    calls=v['counts']
    mod=dict(person=p,arm='B16',status=result['status'],native_session=n,task_ticks=m//20,task_native=m,
        plans=calls['requests'],search_candidates=calls['generated'],feasible=calls['feasible'],fit_samples=identity['count'],
        active_beta_updates=identity['belief']['accepted_beta_update_count'],actual_switches_TASK=0,valid=True,
        truth_in_controller=False,baseline_signatures=8,commands=calls['receipts'],prior=identity['prior_sha'])
    timing=dict(person=p,arm='B16',ticks=len(delta),task_capture_wall_s=delta[:,0].sum()/1e3,
        task_thread_s=delta[:,1].sum()/1e3,fit_ms=(identity['fit_finish'][0]-identity['fit_start'][0])*1e-6,
        **clock_stats(delta[:,0],'capture_period'),**clock_stats(delta[:,1],'thread'))
    return mod,timing
def rt(p):
    d=directory(p,'RT7a')
    get=lambda k:get_json(d,k)
    t=get('evaluation');check_plant(p,t)
    meta=get('run');assert meta['mode']=='science' and not meta['fault'] and meta['lane']==digest('edge/lane.cpp')
    assert 'mirror' in meta['argv'] and 'oracle' in meta['argv'] and 'python_reference' not in meta['argv']
    frozen=read('work/portable_manifest.json');d2=read('frozen_D2.json')
    scoped=set(d2)|{p.as_posix() for root in (Path('.'),Path('edge')) for p in root.glob('rt_*.py')}
    assert meta['source']==digest('frozen_D2.json')
    assert meta['changes']=={k:frozen[k] for k in scoped if d2.get(k)!=frozen[k]}
    assert all(digest(d/f.name)==frozen[f.as_posix()] for f in Path('edge').glob('*.cpp'))
    job=get('job');frozen=read('proof/freeze.json')['subjects'][p]
    assert job==frozen['job'] and t['physical']==frozen['physical']
    np.testing.assert_allclose(truth[p]['beta'],t['beta'],atol=1.e-10,rtol=0)
    b=read(directory(p,'B16')/'id.json');meas=b['measuring']
    assert meas['update_rate_hz']==200 and not meas['latency_s'] and meas['seed']==job['seed']==44104
    assert not any(meas['noise'].values()) and not any(any(x) for k,x in meas.items() if 'bias' in k)
    assert not job['history'] and not (d/'input_snapshot.json').exists()
    static=get('static');fit=sensor_static(static)
    prior=snapshot(static['prior']);live=snapshot(static['model'])
    assert static['prior']==read('proof/initial_prior.json') and static['model']==static['static']
    np.testing.assert_allclose(prior.beta,b['prior']['beta'],rtol=0,atol=1e-12)
    assert live.version==1 and prior.version==0
    result=get('D_RESULT');sd=get('shutdown')
    assert result['status']==sd['status']=='COMPLETE' and sd['closed'] and sd['reaped'] and sd['lane_closed']
    assert sd['revoked'] and not any(sd[k] for k in ('new_steps','unknown','first','secondary','active'))
    x=unpack_np(d,'physical.npy')
    front=np.vstack((get('zero'),np.load(d/'front.npz')['data']))
    n=result['ticks'];assert len(front)==4021 and len(x)==20*n+1 and sd['step']==4020+20*n
    assert np.array_equal(front[-1,13:],x[0,13:]) and np.array_equal(front[0,25:29],np.r_[b['q0'][:2],b['v0'][:2]])
    assert np.all(np.diff(front[:,0])>0) and np.allclose(front[:,0],np.arange(4021)*.00025,atol=1e-10,rtol=0)
    assert get('handoff')['key']==get('config_ack')['confirmed_key']==get('core_init')['key']
    assert get('handoff')['stationary']['stationary_verified'] and get('handoff')['fast_checks']==201 and get('transition')['reused']
    sp=get('support_receipts');assert len(sp)==202 and all(v['applied'] and v['permit_ns']<=v['installed_ns']<=v['ack_ns'] for v in sp[1:])
    np.testing.assert_array_equal(front[1:,7:13],np.repeat(column(sp[:-1],'command_torque_nm'),20,axis=0))
    proof=get('physical_proof');assert proof['verified_native_torque']==20*n and not proof['limit_violations'] and proof['terminal_unused_only']
    core=get('core');fast=get('prewrite');c=get('receipts');clocks=rows(d/'clock.csv')
    traces=get('D_TRACE');phase=column(clocks,'phase');ref=column(traces,'reference_q_rad')
    w=np.c_[column(traces,'measured_force_n'),column(traces,'measured_moment_nm')]
    assert len(c)==len(clocks)==len(traces)==n+1 and len(fast)==n and core['calls']==n
    assert core['native']==core['predictions']==n and not core['fallback']
    launch=get('launch')
    assert len(launch)==110 and get('config_ack')['pid']==sd['worker_pid']
    M=mass(column(traces[:110],'estimated_state')[:,:2],live.beta)
    Mdiff=float(np.max(abs(column(launch,'mass')-M)))
    assert Mdiff<1.e-12 and [u['k'] for u in launch]==list(range(110))
    assert all(v['FAST_valid'] and v['Human20ms_valid'] for v in traces)
    pred=np.load(d/'prediction.npz')['data']
    # Source predictions precede integration. FAST instead uses the newly sampled state.
    assert pred.shape==(n,2,22) and np.isfinite(pred).all()
    q_fast=column(fast,'q')
    np.testing.assert_array_equal(q_fast,column(traces[1:],'estimated_state')[:,:2])
    jump=column(fast,'predicted_wrench')-column(fast,'measured_wrench')
    accel=column(traces[1:],'fast_accel')
    def residual(m):
        tau=torque(q_fast,jump,m.H)
        return np.max(abs(accel+np.linalg.solve(mass(q_fast,m.beta),tau[:,:,None])[:,:,0]-column(fast,'predicted_a')),axis=1)
    error=residual(live)
    prior_error=residual(prior)
    assert np.array_equal(x[::20,25:29],column(traces,'evaluation_only_human_state'))
    np.testing.assert_allclose(x[::20,31:37],w,rtol=0,atol=1e-7)
    np.testing.assert_array_equal(x[1:,7:13],np.repeat(column(c[:-1],'command_torque_nm'),20,axis=0))
    np.testing.assert_array_equal(x[1:,1],np.repeat(np.arange(201,201+n),20))
    assert c[-1]['native_steps']==0 and all(r['native_steps']==20 for r in c[:-1])
    plans=rows(d/'plans.csv');by_id={int(j['idx']):j for j in plans}
    assert len(plans)==len(by_id) and len(plans)>0
    for j in plans:
        k=int(j['k'])
        assert k>int(j['source']) and int(j['worker'])==sd['worker_pid'] and j['output_sha']
        assert c[k+1]['lease_id']==int(j['idx']) and c[k+1]['lease_sha']==j['digest']
    switches=get('switches');events=get('shadow/events');tap=get('tap')
    stream=np.load(d/'shadow/stream.npz')
    assert switches['mode']=='write' and not switches['faults'] and not tap['error'] and tap['exit']==0
    assert events['solves']==1+(n-56)//4 and events['frames']==tap['sent']==len(stream['samples'])==n+1 and not events['errors']
    assert np.array_equal(stream['samples'][:,1],x[::20,0])
    seq=np.ones(n+1,dtype=int);chains=[]
    for e in switches['commits']:
        k=e['k'];u=e['new']
        assert e['prev']==seq[k]==u-1 and e['offer']<=k<=e['offer']+135 and e['ack']==201+k
        assert e['begin']==(201+k)*20 and e['end']==e['old_end']
        assert any(y[:2]==[e['offer'],u] and y[2:6]==e['H'] and y[6:]==e['beta'] for y in events['offers'])
        seq[k+1:]=u
        assert c[k+1]['command_torque_nm']==e['preview'] and c[k+1]['lease_sha']==e['digest'] and c[k+1]['lease_id']==e['request']
        for z in e['feedback']:
            i=z['k'];a=c[i+1]
            assert a['command_torque_nm']==z['tau']==fast[i]['torque'] and a['validation_state']==z['state'] and z['seq']==u
            np.testing.assert_allclose(z['mass'],mass(np.array([z['state'][:2]]),np.array(e['beta']))[0],rtol=0,atol=1e-12)
            assert z['owner']==a['lease_id'] and z['digest']==a['lease_sha']
        follow=[r for r in switches['consumption'] if r['seq']==u]
        used=[]
        for r in follow:
            j=by_id[r['idx']];a=c[r['k']+1]
            assert int(j['worker'])==r['worker'] and int(j['k'])==r['k'] and r['digest']==j['digest']==a['lease_sha']
            assert r['source']>=k and r['key']==e['key'] and r['mapper']==e['mapper']
            # cd_worker.solve checks the full beta against the bound key internally.
            assert np.isfinite(r['cost']) and r['nodes']>=0
            if a['model_version']==u and a['native_steps']==20:used.append(r['k'])
        chains.append(dict(person=p,version=u,offer_k=e['offer'],decision_k=k,decision_s=k*.005,first_effect_s=(k+1)*.005,
            command=201+k+1,ack_ns=c[k+1]['ack_ns'],first_steps=c[k+1]['native_steps'],feedback_probes=len(e['feedback']),
            subsequent_plans=len(follow),plans_applied=len(used),first_plan_k=used[0] if used else None,
            model_key=e['key'],mapper=e['mapper'],commit_wall_ms=e['wall_ns']*1e-6,commit_cpu_ms=e['cpu_ns']*1e-6,
            torque_jump_Nm=np.linalg.norm(np.subtract(c[k+1]['command_torque_nm'],c[k]['command_torque_nm']))))
    for ch in chains:ch['native_steps']=int(np.sum(seq[:-1]==ch['version']))*20
    np.testing.assert_array_equal(seq,stream['active'])
    from continuous import Snapshot
    for e in switches['commits']:
        mask=seq[1:]==e['new']
        error[mask]=residual(Snapshot(np.array(e['H']),np.array(e['beta']),e['new']))[mask]
    assert max(error)<1.e-10
    for i,r in enumerate(c):
        assert r['applied'] and r['permit_ns']<=r['installed_ns']<=r['ack_ns'] and r['receipt_index']==201+i and r['effect_step']==20*(201+i)
        assert r['model_version']==seq[i] and r['validation_model_version']=='belief_'+str(seq[i])
        if i:
            z=fast[i-1]
            assert r['parent']==200+i==z['predecessor'] and z['written'] and z['torque']==r['command_torque_nm']
            assert r['lease_sha']==r['stage1g_reference_schedule_digest']
    stats=metrics(p,'TASK',x,ref[:-1],column(c[:-1],'q_ref_rad'),w[:-1],column(traces[:-1],'clearance_m'),t,get('limits'))
    assert stats['physical_ok'] and not get('dynamics')['mismatch']
    numer=get('numerics');assert numer['observer']==numer['fast']==n+201 and numer['oracle']
    mod=dict(person=p,arm='RT7a',status=sd['status'],native_session=sd['step'],task_ticks=n,task_native=n*20,
       commands=n,applied_task_issued=n-1,terminal_unused=1,support_ACK=201,observer=numer['observer'],FAST=numer['fast'],
       model_key=get('core_init')['key'][1],mass_samples=110,mass_max_abs=Mdiff,worker_pid=sd['worker_pid'],
       fast_accel_max_abs=max(error),prior_countercheck_max_abs=max(prior_error),fast_recomputed=n,
       cancelled=len(get('worker_events')['cancelled']),plan_first_effect_checks=len(plans),
       switch_trials=len(switches['trials']),switch_mode=switches['mode'],
       plans=len(plans),search_plans=sum(a['kind']!='rest' for a in plans),rest=sum(a['kind']=='rest' for a in plans),
       cpp=core['native'],predictions=core['predictions'],fallback=core['fallback'],L6_frames=events['frames'],L6_solves=events['solves'],
       offers=len(events['offers']),actual_switches_TASK=len(chains),switched_native=int((seq[:-1]>1).sum())*20,
       subsequent_plans=len(switches['consumption']),subsequent_plans_applied=sum(v['plans_applied'] for v in chains),
       truth_in_controller=False,valid=True,static_beta_recheck=fit['check_beta'],static_H_recheck=fit['check_H_m'],
       physical_min_mm=stats['min_clearance_mm'],acc_node_ratio=stats['acc_ratio'],grid_E_entry=E(live.beta-t['beta']))
    if (d/'latency.csv').exists():lat=rows(d/'latency.csv')
    else:
        with gzip.open(d/'latency.csv.gz','rt',encoding='utf-8-sig') as f:lat=list(csv.DictReader(f))
    assert len(lat)==n+1
    assert c[1]['source_capture_ns']<c[-1]['source_capture_ns']
    samples=np.array([int(r['source_ns']) for r in lat],np.int64)
    np.testing.assert_array_equal(samples[:-1],column(c[1:],'source_capture_ns'))
    dt=np.diff(samples)*1.e-6
    cpu=column(lat[:-1],'cpu_until_frame_end').astype(float)*1e-6
    timing=dict(person=p,arm='RT7a',ticks=n,task_capture_wall_s=dt.sum()/1000,task_thread_s=cpu.sum()/1000,
       **clock_stats(dt,'capture_period'),**clock_stats(cpu,'thread'),**clock_stats(stream['ns'][:,1]*1.e-6,'L6'),
       **clock_stats(np.array([float(z['solve_ms']) for z in plans if z['solve_ms']]),'planner_solve'))
    full=np.vstack((front[:-1],x))
    assert np.allclose(full[:,0],np.arange(len(full))*.00025,rtol=0,atol=1e-9)
    q=np.c_[full[:,25:27],full[:,13:19]];v=np.c_[full[:,27:29],full[:,19:25]]
    data=dict(time_s=full[:,0],qpos=q,qvel=v,cmd_id=full[1:,1].astype(int),ctrl=full[1:,7:13],
       measurement_s=full[::20,0],stage=np.r_[np.repeat('STATIC_SUPPORT',201),phase],
       reference=np.vstack((np.tile(np.r_[np.deg2rad([5,10]),np.zeros(4)],(201,1)),np.c_[ref,column(traces,'reference_dq_rad_s'),column(traces,'reference_ddq_rad_s2')])),
       estimated=np.vstack((np.full((201,4),np.nan),column(traces,'estimated_state'))),
       wrench=full[::20,31:37],sleeve_m=full[::20,4],model_version=seq,source=d.as_posix())
    if file(p,'RT7a').exists():
        with np.load(file(p,'RT7a')) as old:
            for key,val in data.items():np.testing.assert_array_equal(old[key],val)
    else:np.savez_compressed(file(p,'RT7a'),**data)
    return mod,timing,chains
if __name__=='__main__':
    raise SystemExit('Use run.py score')
    for p in sys.argv[1:] or PEOPLE:
        print(p,baseline(p)[0],flush=True)
        if (directory(p,'RT7a')/'exit').exists():print(rt(p)[0],flush=True)
