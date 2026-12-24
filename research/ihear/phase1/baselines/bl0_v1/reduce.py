"""Deterministic RT2 service-boundary scorer plus positive-step ownership."""
from common import H,HERE,np,read,sha,T
from collections import Counter
import json,sys,hashlib,time,gzip
from pathlib import Path

def stats(x):
    if not len(x):return {}
    return dict(zip(('n','mean','p50','p95','p99','max'),[len(x),np.mean(x),*np.percentile(x,[50,95,99,100])]))
def dump(p,v):
    p.write_text(json.dumps(v,ensure_ascii=False,indent=1,default=lambda x:x.tolist(),allow_nan=False))
def sig(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def pick(x,cols):return {k:x.get(k) for k in cols.split()}
def physics(z):
    # Source: RT2 score.py, same left endpoint, force-rate and two differences.
    idx=np.flatnonzero(z['stage']=='TASK');idx=np.arange(idx[0],min(len(z['time_s']),idx[-1]+2))
    t=z['time_s'][idx];dt=np.diff(t);assert np.allclose(dt,.005,atol=1e-9,rtol=0)
    f=z['physical_cuff_force_world_n'][idx];m=z['physical_cuff_moment_world_nm'][idx]
    fn=np.linalg.norm(f,axis=1);mn=np.linalg.norm(m,axis=1);fr=np.linalg.norm(np.diff(f,axis=0)/dt[:,None],axis=1)
    true=z['evaluation_only_human_state_rad_rad_s'][idx];q=true[:,:2];v=true[:,2:];a=np.diff(v,axis=0)/dt[:,None];j=np.diff(a,axis=0)/((dt[:-1]+dt[1:])*.5)[:,None]
    track=np.degrees(q-z['reference_q_rad'][idx]);ph=z['task_phase'][idx][:-1]
    phase={}
    for name in ('TASK','OUTBOUND','HOLD','RETURN'):
        mask=ph==name if name!='TASK' else np.ones(len(dt),bool)
        w=dt[mask];st=float(w.sum());validj=mask[1:]&mask[:-1]
        if len(w)<2:continue
        def rms(x):return np.sqrt(np.average(x[mask]**2,weights=w,axis=0))
        def peak(x):return np.max(np.abs(x[mask]),axis=0)
        phase[name]=dict(n=len(w),time=st,jf=fn[:-1][mask]@w,jm=mn[:-1][mask]@w,
            fmean=fn[:-1][mask]@w/st,mmean=mn[:-1][mask]@w/st,fpeak=peak(fn[:-1]),mpeak=peak(mn[:-1]),
            fr=rms(fr),frpeak=peak(fr),v=rms(v[:-1]),vp=peak(v[:-1]),a=rms(a),ap=peak(a),
            j=np.sqrt(np.average(j[validj]**2,axis=0,weights=dt[:-1][validj])),jp=np.max(abs(j[validj]),axis=0),track=rms(track[:-1]),
            trackpeak=peak(track[:-1]),span_deg=np.ptp(np.degrees(q[:-1][mask]),axis=0))
    return phase,idx,t
def stable(d):
    if isinstance(d,dict):
        return {k:stable(v) for k,v in d.items() if not (k.endswith(('_ns','_ms','_us')) or k.startswith('host_') or k in ('source_to_final_host_s','original_request_host_age_ms_profile','revalidation_host_age_ms_profile'))}
    if isinstance(d,list):return list(map(stable,d))
    return d
def score(p,out):
    tag=p.name if p!=T/'B' else 'RT2'
    zdir=p/'native'; f=zdir/'trace.npz'
    if not f.exists():
        return dict(status='NO_TRACE',reason=read(p/'result.json') if (p/'result.json').exists() else 'pending')
    z=np.load(f);ph,idx,t=physics(z)
    s=read(zdir/'summary.json');task=s['task']
    a=read(zdir/'runtime_artifacts.json')
    wall=a['wall_physics']
    rows=[r for r in wall['command_receipts'] if t[0]-1e-9<=r['start_physics_s']<t[-1]-1e-9]
    req=[r for r in a['requests'] if r['stage']=='TASK']
    ds=a['task_decisions']
    actions=[pick(d,'phase decision_request_time_s activation_timestamp_s actual_schedule_start_physics_s executed_label executed_action_delta_q_rad plan_activated activation_outcome activation_rejected_reason belief_sequence_used') for d in ds]
    sigs=dict(trace=sha(f),actions=sig(actions),guards=sig(stable({k:a[k] for k in ('activation_validations','safe_fallback_events','rolling_splice_events','return_commit_attempts','sample_supported_dwell','sample_supported_arrival')})),
        task=sig(stable(task)),requests=sig([pick(r,'request_id stage source_sample_time_s outcome reason fallback_intervals fallback_supervisor_modes') for r in req]))
    receipts=[pick(r,'receipt_index source_sample_time_s start_physics_s end_physics_s native_steps applied command_torque_nm supervisor_mode q_ref_rad dq_ref_rad_s validation_model_version') for r in rows]
    sigs['writes']=sig(receipts)
    timed=[r for r in rows if r.get('applied') and r.get('native_steps',0)>0]
    native=[r for r in wall['native_states_evaluation_only'] if t[0]+1e-9<r['time_s']<=t[-1]+1e-9]
    cmd=np.array([r['command_torque_nm'] for r in timed])
    nativecmd=np.array([r['command_torque_nm'] for r in native])
    nq=np.array([r['qpos_evaluation_only']+r['qvel_evaluation_only'] for r in native])
    nt=np.array([r['time_s'] for r in native])
    sigs['native_state']=hashlib.sha256(nq.tobytes()).hexdigest()
    sigs['native_cmd']=hashlib.sha256(nativecmd.tobytes()).hexdigest()
    rt_ms=[(r['activation_ns']-r['sensor_capture_ns'])/1e6 for r in req if r.get('activation_ns')]
    capture=[(r['apply_ns']-r['source_capture_ns'])/1e6 for r in timed]
    host=[r['source_capture_ns'] for r in timed]
    step_ms=[(r['host_step_finish_ns']-r['host_step_start_ns'])/1e6 for r in native]
    modes=Counter(r['supervisor_mode'] for r in timed)
    ev=read(p/'events.json') if (p/'events.json').exists() else None
    elapsed=read(p/'result.json')['wall'] if (p/'result.json').exists() else read(p/'RESULT.json')['wall']
    timing=dict(episode_incl_join_s=elapsed,task_host_s=(timed[-1]['apply_ns']-host[0])/1e9,
        worker_ms=stats([r['compute_ms'] for r in req if r.get('compute_ms')!=None]),
        age_ms=stats(rt_ms),ge55=sum(x>=55 for x in rt_ms),ge100=sum(x>=100 for x in rt_ms),
        acquisition_to_apply_ms=stats(capture),period_ms=stats(np.diff(host)/1e6),
        native_step_ms=stats(step_ms),native_step_sum_s=sum(step_ms)/1e3,apply_gt5=sum(x>5 for x in capture),
        branch_wall=ev['branch_wall'] if ev else None)
    if ev:
        timing['hook_ms']=stats([r['hook_ms'] for r in ev['events']])
        timing['session_step_with_monitor']=ev['timing']
    checks=dict(complete=s['status']=='COMPLETE' and not s.get('abort_reason'),execution=all(d['plan_activated'] and d['activation_outcome']=='ACTIVATED' for d in ds),
        requests=all(r['outcome']=='ACTIVATED' for r in req) and len(req)==len(ds),
        authority=len(rows)==len(timed)==len(t)-1 and all(r['native_steps']==20 for r in timed) and len(native)==20*len(timed),
        cmd_match=np.array_equal(np.repeat(cmd,20,axis=0),nativecmd),
        native_grid=np.allclose(np.diff(np.r_[t[0],nt]),.00025,atol=1e-9,rtol=0),
        physical=not wall['phase_limit_violations'] and not task['shank_bed_contact_sample_count_evaluation_only'] and not task['mujoco_warning_counts']
             and task['minimum_true_physical_clearance_m_evaluation_only']>=0 and task['minimum_session_clearance_m_deployable']>=0 and task['peak_robot_torque_fraction']<=1
             and task['peak_force_n']<=200 and task['peak_moment_nm']<=60,
        activation=all(x['feasible'] and not x['truth_consumed'] for x in a['activation_validations']),
        spliced=all(x['outcome']=='SPLICED' for x in a['rolling_splice_events']),
        causal=not s['truth_firewall']['human_q_dq_truth_in_controller'] and not s['truth_firewall']['hidden_geometry_in_controller'],
        committed=any(x['accepted'] for x in a['return_commit_attempts']),closed=a['executor_closed'] and not a['exception'] and not a['finalization_exception'],
        task_clock=task['boundary_interval_relation_holds'] and len(ph)==4 and len(t)-1==task['integration_interval_count'])
    if ev:
        checks['step_sum']=abs(sum(r['actual']['JF'] for r in ev['events'])-ph['TASK']['jf'])<1e-6
    np.savez_compressed(out/(tag+'_writes.npz'),t=t[:-1],cmd=cmd,q=[r.get('q_ref_rad') for r in timed],dq=[r.get('dq_ref_rad_s') for r in timed],
                        native_time=nt,native_qv=nq,native_cmd=nativecmd)
    return dict(status=s['status'],abort=s['abort_reason'],checks=checks,valid=all(checks.values()),phases=ph,task=task,
      counts=dict(receipts=len(rows),native=len(native),modes=modes,requests=len(req),generated=sum(d['candidate_count'] for d in ds),
        feasible=sum(d['feasible_candidate_count'] for d in ds),splices=Counter(x['outcome'] for x in a['rolling_splice_events']),
        protection=Counter(r['event'] for r in a['safe_fallback_events']),wait_intervals=sum(r['fallback_intervals'] for r in req)),
      actions=actions,hashes=sigs,timing=timing)
if __name__=='__main__':
    dest=H/'scores';dest.mkdir(exist_ok=True)
    for tag in sys.argv[1:]:
        p=T/'B' if tag=='RT2' else H/'runs'/tag
        result=score(p,dest)
        dump(dest/(tag+'.json'),result)
        print(tag,result['status'],[k for k,v in result.get('checks',{}).items() if not v],result.get('phases',{}).get('TASK',{}).get('jf'))

