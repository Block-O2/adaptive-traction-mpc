"""Independently reconcile raw TASK writes, physical samples and polynomial forks."""
import json
from pathlib import Path
import pstats
import sys
from collections import Counter
import numpy as np

root=Path(__file__).resolve().parent
folder=root/'evidence/runs'/sys.argv[1]
read=lambda name:json.loads((folder/name).read_bytes())
result,decisions,trace=map(read,['D_RESULT.json','D_DECISIONS.json','D_TRACE.json'])
r=read('receipts.json')
fast=read('fast.json')
s=np.load(folder/'physical.npz')['samples']
dense=np.load(folder/'dense.npy')
assert len(s)==len(dense)==result['task_native_steps']+1
np.testing.assert_array_equal(s[:,25:31],dense[:,7:13])
np.testing.assert_array_equal(s[:,31:37],dense[:,1:7])
np.testing.assert_allclose(np.diff(s[:,0]),.00025,atol=1e-12,rtol=0)
prior=r[0]
applied=[x for x in r[1:] if x['applied']]
off=0
for i,rec in enumerate(applied):
    n=rec['native_steps']
    assert rec['start_physics_s']==prior['end_physics_s']==rec['source_sample_time_s']==fast[i]['time']
    assert rec['receipt_index']==prior['receipt_index']+1==fast[i]['predecessor']+1
    assert rec['supervisor_mode']=='TRACK' and 0<=n<=20 and (n==20 or i==len(applied)-1)
    assert fast[i]['written'] and rec['command_torque_nm']==fast[i]['torque']
    rows=s[off+1:off+n+1]
    assert np.all(rows[:,1]==rec['receipt_index']) and np.all(rows[:,7:13]==rec['command_torque_nm'])
    prior,off=rec,off+n
assert off+1==len(s)
lookup={rec['receipt_index']:rec for rec in applied}
prev=None
forks=0
for row in decisions:
    if not row['normal_plan_applied']:continue
    rec=lookup[row['receipt']]
    assert rec['stage1g_reference_schedule_digest']==row['digest']
    assert rec['start_physics_s']==row['time_s']
    jet=[rec['q_ref_rad'],rec['dq_ref_rad_s'],rec['stage1g_reference_acceleration_rad_s2']]
    if prev:
        # Phase transitions may interrupt a stationary plan, whose jet is constant.
        np.testing.assert_array_equal(jet, [prev['end_q'],prev['end_v'],prev['end_a']])
        forks+=1
    prev=row
stats=pstats.Stats(str(folder/'task.prof')).stats
# Identify actual code by filename and function (covers imported aliases and nested wrappers).
watch={'light_packet': ['certify','brake','mechanics','certify_boxes','check_box','in_band','samples','qbox'],
       'optimize':['admit','enclosing'], 'geometry_fast44':['for_owner','geometry'], 'geometry41':['geometry'],
       'integer_boxes44':['enclosure','subcell','polygon'], 'fast42':['unique'], 'event_coverage':['prepare_events'],
       'bernstein42':['qbox','halves','polygon'], 'light_drive':['next_ok'], 'robot_stop':['command'],
       'external_execution':['__init__','advance'], 'shared_tail':['__call__'], 'exact_completion':['completion'],
       'search44':['search'], 'physical_candidate':['inspect_candidate','gap_bounds'],
       'light_policy':['components','decide'], 'scientific_guard':['write','checked_step']}
counts={m+'.'+n:sum(v[1] for (f,l,k),v in stats.items() if Path(f).stem==m and k==n)
        for m,names in watch.items() for n in names}
assert not any(v for k,v in counts.items() if k.split('.')[0] not in ('physical_candidate','scientific_guard','light_policy'))
assert counts['scientific_guard.checked_step']==off and counts['scientific_guard.write']==len(fast)
w=s[:,31:37]
f=np.linalg.norm(w[:,:3],axis=1)
dt=np.diff(s[:,0])
duration=sum(dt)
plans=read('plans.json')
rejected=Counter(x['reason'].split(' lower ')[0] for row in plans for x in row['rejected'])
gaps=dict(zip(np.load(folder/'physical.npz')['parts'],s[:,2:7].min(axis=0)))
def deriv_peak(vals):
    return np.max(abs(np.diff(vals,axis=0)/dt[:,None]),axis=0).tolist() if len(dt) else None
meas=dict(result=result,steps=off,writes=len(applied),first_receipt=applied[0]['receipt_index'] if applied else None,
          last_receipt=prior['receipt_index'],C2_handoffs=forks,checked_calls=counts,rejections=rejected,
          mean_force_N=float(np.sum((f[:-1]+f[1:])*dt/2)/duration) if duration else None,
          integral_Ns=float(np.sum((f[:-1]+f[1:])*dt/2)),peak_force_N=max(f),
          peak_moment_Nm=max(np.linalg.norm(w[:,3:],axis=1)),physical_min_m=gaps,
          peak_velocity=np.max(abs(s[:,27:29]),axis=0).tolist(),peak_acceleration=np.max(abs(s[:,29:31]),axis=0).tolist(),
          peak_native_jerk=deriv_peak(s[:,29:31]),peak_force_rate=max(np.linalg.norm(np.diff(w[:,:3],axis=0),axis=1)/dt,default=None),
          peak_reference_jerk=np.max(np.abs([row['selected'] for row in decisions if row['normal_plan_applied']]),axis=0).tolist() if applied else None,
          first=s[0].tolist(),last=s[-1].tolist())
(folder/'verified.json').write_text(json.dumps(meas,indent=2,allow_nan=False))
print(sys.argv[1],result['status'],off,'steps',forks,'C2 handoffs')

