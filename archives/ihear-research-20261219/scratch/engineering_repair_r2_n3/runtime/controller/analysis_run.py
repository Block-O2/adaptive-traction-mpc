"""Evaluation-only metrics; parent schedule identity is maintained across suffix carry."""
from collections import Counter
import json,sys
from pathlib import Path
import numpy as np
P=Path(__file__).resolve().parent
load=lambda p:json.loads(p.read_text())
dt=.00025
def quant(x):
    return np.quantile(x,[.5,.95,1]).tolist() if len(x) else []
def rms(x):return np.sqrt(np.mean(x*x,axis=0))
def assess(p):
    result=load(p/'D_RESULT.json')
    rows=load(p/'D_TRACE.json')
    dec=load(p/'D_DECISIONS.json')
    attempts=load(p/'plans.json')
    own=load(p/'D_NATIVE_OWNERSHIP.json')
    events=load(p/'D_EVENTS.json')
    dense=np.load(p/'dense.npy')
    if len(dense)<2:return dict(result=result)
    t=dense[:,0];f=dense[:,1:4];m=dense[:,4:7];q,v,a=np.rad2deg(dense[:,7:9]),np.rad2deg(dense[:,9:11]),np.rad2deg(dense[:,11:13])
    rate=np.linalg.norm(np.diff(f,axis=0),axis=1)/dt;j=np.diff(a,axis=0)/dt
    entry=load(p/'D_HANDOFF.json')
    assert len(dense)-1==result['task_native_steps']
    assert np.allclose(np.diff(t),dt,atol=2e-14,rtol=0)
    decisions={d['request_id']:d for d in dec if d['normal_plan_applied']}
    assert all(d['events']==21 for d in decisions.values())
    phases=[];modes=[];ages=[];delays=[];plan_delays=[];actual=[]
    previous_epoch=-1e30;origin='WITNESS'
    latest=None
    for i,rec in enumerate(own):
        r=rec['receipt_object'];d=decisions.get(rec['request'])
        n=int(round((rec['epoch']-t[0])/dt))
        assert r['applied'] and r['native_steps']==20 and r['supervisor_mode']=='TRACK'
        assert abs(t[n]-r['start_physics_s'])<1e-9 and np.all(dense[n+1:n+21,-1]==r['receipt_index'])
        assert rec['digest']==r['stage1g_reference_schedule_digest'] and r['stage1g_reference_schedule_epoch_s']<=rec['epoch']
        if d:
            assert d['digest']==rec['digest'] and d['events']==21 and d['residual_measurement']['source_sample_s']==r['source_sample_time_s']
            latest=d
            if d['mode']=='MPC':
                previous_epoch=d['epoch'];origin='MPC'
            if d['mode']=='WITNESS':origin='WITNESS'
        age=(r['start_physics_s']-r['source_sample_time_s'])*1000
        assert 0<=age<100
        ages.append(age);delay=(r['apply_ns']-r['source_capture_ns'])/1e6
        delays.append(delay)
        if d:plan_delays.append(delay)
        phase=rows[i]['phase']
        if d:phase=d['phase']
        # At a transition, the native row records pre-transition state.
        if rec['request'] is not None and not d and rows[i].get('resource_mode')!='STOPPING' and any(e.get('new')=='HOLD' and abs(e['time_s']-rec['epoch'])<1e-9 for e in events):
            phase='HOLD'
        delta=rec['epoch']-previous_epoch
        if result['resource']['stop_epoch_s'] is not None and rec['epoch']>=result['resource']['stop_epoch_s']-1e-10:mode='停车'
        elif phase=='HOLD':mode='HOLD'
        elif origin=='MPC' and delta<.04-1e-8:mode='MPC'
        elif origin=='MPC' and delta<.075-1e-8:mode='35ms恢复'
        elif origin=='WITNESS':mode='旧见证'
        else:mode='完成尾段'
        modes.append(mode);phases.append(phase)
        if d and d['mode']=='MPC' and n+160<len(t):
            actual.append(dict(epoch=d['epoch'],phase=phase,i=i,n=n,pred=d['pred'],measured=float(np.trapezoid(np.linalg.norm(f[n:n+161],axis=1))/160),refj=d['j'],spread=d['range_N'],rank=d['rank'],coord=d['progress'],qerror=np.rad2deg(np.array(rows[i]['estimated_state'][:2])-rows[i]['reference_q_rad']).tolist()))
    assert len(own)*20==result['task_native_steps'] or result['status']!='COMPLETE'
    actual=[r for r in actual if modes[r['i']:r['i']+8]==['MPC']*8 and not any(own[k]['request'] is not None for k in range(r['i']+1,min(len(own),r['i']+8)))]
    refs=np.rad2deg([row['reference_q_rad'] for row in rows]);qr=np.rad2deg([row['evaluation_only_human_state'][:2] for row in rows])
    force=np.linalg.norm(f,axis=1);moment=np.linalg.norm(m,axis=1)
    E=np.array([r['pred']-r['measured'] for r in actual])
    actions=[d for d in dec if d['normal_plan_applied'] and d['mode']=='MPC']
    changes=[];rates=[];active=[];actual_diff=[]
    for d in actions:
        n=int(round((d['epoch']-t[0])/dt))
        if n+160>=len(t):continue
        S=np.rad2deg(np.abs(np.array(entry['all_limits']['outbound_goal_target_rad'])-entry['all_limits']['start_return_target_rad']))
        dq=(q[n+160]-q[n])/S/.04
        rates.append(float((dq[0]-dq[1])*(1 if d['phase']=='OUTBOUND' else -1)))
        active.append(np.max(abs(np.array(d['j'])))>1e-9)
    phase_modes={ph:dict(Counter(m for m,fph in zip(modes,phases) if fph==ph)) for ph in set(phases)}
    S=np.rad2deg(np.array(entry['all_limits']['outbound_goal_target_rad'])-entry['all_limits']['start_return_target_rad'])
    start=np.rad2deg(entry['all_limits']['start_return_target_rad'])
    curve=[]
    for i in sorted(set(list(range(0,len(rows),100))+[len(rows)-1])):
        curve.append([round(rows[i]['task_elapsed_s'],4),rows[i]['phase'],*qr[i].tolist(),float(np.mean((qr[i]-start)/S))])
    term=[]
    for e in events:
        if e['event']=='PHASE_CHANGE':
            k=round((e['time_s']-t[0])/dt)
            term.append(dict(new=e['new'],t=e['time_s']-t[0],q=q[k].tolist(),v=v[k].tolist()))
    out=dict(result=result,counts=dict(Counter(modes)),by_phase=phase_modes,phase_change=term,force=[force.mean(),force.max()],mean=float(np.trapezoid(force)/(len(t)-1)),impulse=float(np.trapezoid(force)*dt),moment=[float(np.trapezoid(moment)/(len(t)-1)),float(moment.max())],rate=[rms(rate),np.quantile(rate,.95),rate.max()],velocity=rms(v).tolist(),acc=rms(a).tolist(),jerk=rms(j).tolist(),axis_peak=[np.max(abs(x),axis=0).tolist() for x in [v,a,j]],track_rms=rms(qr-refs).tolist(),end_q=q[-1].tolist(),end_v=v[-1].tolist(),peak_retreat_deg=np.max(np.maximum.accumulate(q[:max(1,phases.count('OUTBOUND')*20)],axis=0)-q[:max(1,phases.count('OUTBOUND')*20)],axis=0).tolist(),halfms_force=float(np.trapezoid(force[::2])/(len(force[::2])-1)),coarse5_force=float(np.trapezoid(force[::20])/(len(force[::20])-1)),delays=quant(delays),plan_delays=quant(plan_delays),planning=quant([d['planning_ms'] for d in dec]),normal_ms=quant([d['normal_ms'] for d in dec]),stop_ms=quant([d['stop_ms'] for d in dec]),age_ms=quant(ages),curve=curve,windows=actual,nontrivial=float(np.mean(active)) if active else None,coord=quant(rates),range_coord=[min(rates),max(rates)] if rates else [],pred_error=[float(np.mean(E)),float(np.mean(abs(E))),float(rms(E))] if len(E) else [],latches=sum(d['mode']=='RECOVERY_LATCH' for d in dec),plan_modes=dict(Counter(d['mode'] for d in dec)),attempts=len(attempts),reject_types=dict(Counter(e[2].split(':')[0][:70] for d in attempts for e in d['rejected'])),journal=len(own),protection_events=dict(Counter(e['event'] for e in events)))
    return out
if __name__=='__main__':
    for tag in sys.argv[1:]:
        output=assess(P/'runs'/tag)
        (P/'runs'/tag/'evaluation.json').write_text(json.dumps(output,indent=1))
        print(tag,output['result']['status'],output.get('counts'),output.get('mean'))
