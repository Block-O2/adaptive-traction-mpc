"""Read-only checks of the physical evidence, with one gate file per case."""
import sys, hashlib, itertools
from records import *
mode=sys.argv[1]
p=BASE/'runs'/mode
load=lambda k:get(p,k)
r=load('D_RESULT')
a=actual(p)
h=load('D_HANDOFF')
spec=h['all_limits']
identity=load('identity')
commands=load('receipts')
pred,commands=commands[0],commands[1:]
journal=load('D_NATIVE_OWNERSHIP')
ticks=load('D_TRACE')
decisions=load('D_DECISIONS')
plans=load('planning')
leases={d['request_id']:d for d in decisions}
guard=load('authority')
native=load('native_metrics')
truth=native['true_physics']
fast=load('fast')
timings=load('service')
parts=splits(p,len(a))
checks={}
def check(k,v):
    checks[k]=bool(v)
    if not v:print('check failed',k)
def limit(k):return np.array(spec['task_joint_'+k+'_limit_rad_s'+('2' if k=='acceleration' else '')])
def inside(x,key):
    lim=np.array(identity[key])
    return np.all((x>=lim[:,0])&(x<=lim[:,1]))
check('identifier_off',not any(get(BASE/'measurements'/mode,'identifier_calls').values()) and
      load('identifier_off')['fit_performed']==False and h['belief_sequence']==351
      and r['identifier_residual_updates_TASK']==r['model_updates_TASK']==0)
check('start',hashlib.sha256(np.load(p/'handoff.npy').tobytes()).hexdigest()==get(BASE/'runs/A','identity')['state'])
check('complete',r['status']=='COMPLETE' and r['phase']=='COMPLETE' and r['hold_completed'] and r['task_elapsed_s']<=30.)
check('native_grid',len(a)-1==r['task_native_steps']==20*len(commands) and
      np.max(abs(np.diff(a[:,0])-DT),initial=0)<1e-12 and len(commands)==len(journal)==len(fast))
check('receipt_order',len(commands)==len(ticks)-1 and all(
    c['receipt_index']==pred['receipt_index']+i+1==f['predecessor']+1==t['receipt_index']==j['receipt']==cost['receipt']
    and c['applied'] and c['supervisor_mode']=='TRACK' and c['native_steps']==20 and f['written']
    and c==j['receipt_object'] and c['validation_model_version']=='belief_351'
    and c['start_physics_s']==t['time_s']==c['source_sample_time_s']==a[20*i,0]==f['time']==t['source_s']
    and c['end_physics_s']==a[20*i+20,0] and not t['safety_reason']
    and c['bat_written_ns']<=c['bat_committed_ns'] and c['bat_written_ns']==cost['written_ns']
    and c['command_torque_nm']==f['torque']==t['applied_torque_nm']
    for i,(c,j,f,t,cost) in enumerate(zip(commands,journal,fast,ticks,timings))))
check('native_torque_and_owner',len(a)==20*len(commands)+1 and all(
    np.all(a[i*20+1:i*20+21,1]==c['receipt_index']) and
    np.all(a[i*20+1:i*20+21,7:13]==c['command_torque_nm']) for i,c in enumerate(commands)))
check('fresh_lease',all(
    (d:=leases[c['bat_review']])['first_step']<=c['bat_step']==identity['start_step']+20*i<=d['exclusive_step']-20
    and d['exclusive_step']==d['first_step']+200 and d['time_s']==d['source_s']==c['stage1g_reference_schedule_epoch_s']
    and 0<=c['start_physics_s']-d['source_s']<.1 and d['digest']==c['stage1g_reference_schedule_digest']==j['digest']
    and c['bat_origin']==d['origin']<=d['time_s'] and c['bat_age']==c['start_physics_s']-d['origin']
    and c['bat_origin_digest']==d['origin_digest'] and d['phase']==ticks[i]['service_phase']
    and j['request']==(d['request_id'] if c['bat_step']==d['first_step'] else None)
    for i,(c,j) in enumerate(zip(commands,journal))))
req={x['request_id']:x for x in native['requests'] if x['stage'].startswith('STAGE1G_BAT1')}
check('activation',len(req)==len(leases)==len(decisions)==sum(j['request'] is not None for j in journal) and all(
    d['normal_plan_applied'] and req[k]['outcome']=='ACTIVATED' and req[k]['source_sample_time_s']==d['source_s']
    and req[k]['source_simulation_version']['physics_step']==d['first_step']
    and d['review_start_ns']<=d['review_end_ns']<=d['committed_ns']
    and d['receipt']==commands[(d['first_step']-identity['start_step'])//20]['receipt_index']
    for k,d in leases.items()))
check('period',all(0<b['first_step']-a0['first_step']<=200 and
      (a0['phase']!=b['phase'] or b['first_step']-a0['first_step']==200) for a0,b in zip(decisions,decisions[1:])))
joins=np.array([d['join'] for d in decisions if 'join' in d]).reshape(-1,3)
check('c2',len(joins)==len(decisions) and np.all(joins<=1e-10))
ref=reference(p,len(a))
actual_ref=np.array([[c[k] for k in ('q_ref_rad','dq_ref_rad_s','stage1g_reference_acceleration_rad_s2')] for c in commands])
error=None
if len(commands) and len(a)==20*len(commands)+1 and np.isfinite(ref).all():
    error=np.max(abs(ref[:-1:20,:3]-actual_ref),axis=(0,2))
check('original_plan_replay',error is not None and np.all(error<1e-9))
check('bat_selection',all(d['counts']['attempts']<=91 and d['legal']>=1 and d['choice']['status']=='passed'
    and (d['selected']=='new' or d['incumbent']=='passed') for d in plans) and
    (sum(d['plan_call'] for d in plans)==2 if mode=='A' else all(d['plan_call'] for d in plans)))
check('phase_and_dwell',list(parts)==['OUTBOUND','HOLD','RETURN','TASK'] and
    (parts['HOLD'][1]-parts['HOLD'][0])*DT>=.5 and all(
      ticks[end//20]['endpoint_receipt_ok'] and arrived(a[end,25:29],phase)
      and arrived(np.array(ticks[end//20]['estimated_state']),phase)
      for phase,(_,end) in list(parts.items())[:3]) and
    np.all(arrived(a[parts['HOLD'][0]:parts['HOLD'][1]+1,25:29],'HOLD')) and
    load('return_guard')['action']=='COMPLETE')
check('limits',np.isfinite(a).all() and np.min(a[:,2:7])>=0 and inside(a[:,25:27],'rom') and inside(a[:,13:19],'robot_rom') and
    np.all(abs(a[:,7:13])<=identity['torque']) and np.all(abs(a[:,19:25])<=identity['robot_v']) and
    np.all(abs(a[:,27:29])<=limit('velocity')) and np.all(abs(a[:,29:31])<=limit('acceleration')) and
    np.max(np.linalg.norm(a[:,31:34],axis=1))<=identity['force'] and np.max(np.linalg.norm(a[:,34:37],axis=1))<=identity['moment'])
check('protections',not guard['revoked'] and not guard['warnings'] and not guard['limit_violations'] and
    truth['step_count']['TASK']==len(a)-1 and truth['shank_bed_contact_steps']['TASK']==truth['rom_violation_steps']['TASK']==0)
v=dict(decision='PASS' if all(checks.values()) else 'FAIL',mode=mode,checks=checks,native_steps=len(a)-1,
    receipts=len(commands),takeovers=len(joins),join=np.max(joins,axis=0,initial=0),replay_error=error,
    actual_age_max=max((c['bat_age'] for c in commands),default=None),task_s=(len(a)-1)*DT)
write(p/'verification.json',v)
print(v)
if v['decision']!='PASS':sys.exit(1)
