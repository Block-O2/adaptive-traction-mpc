"""Read-only reduction of the first rejected pool and its preceding physical history."""
from pathlib import Path
import json, sys, pickle, hashlib
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

root=Path(__file__).resolve().parent
sys.path[:0]=[str(root/'runtime/controller'),str(root/'runtime')]
import baseline
from physical_candidate import gap_bounds
from frozen_commissioning import INPUTS,INPUT_SHA
blob=INPUTS.read_bytes()
assert hashlib.sha256(blob).hexdigest()==INPUT_SHA
env=pickle.loads(pickle.loads(blob)[0])['scheduler'].clearance_evaluator.envelope
folder=root/'evidence/runs/nominal_c3'
read=lambda n:json.loads((folder/n).read_bytes())
plans=read('plans.json')
row=plans[-1]
assert row['failure']=='NO_ADMISSIBLE_NORMAL_CANDIDATE'
q,v,a=np.asarray(row['reference'])
t=np.linspace(0,.05,11)
cases=[]
for item in row['rejected']:
    j=np.asarray(item['z'])*row['acceleration']/.05  # OUTBOUND sign is positive on both axes
    h=t[:,None]
    qs=q+h*(v+h*(a/2+h*j/6))
    gap=env.margins(qs)['distal_shank_m']
    lower=gap_bounds(env,qs,row['velocity'],row['acceleration'],.005)['distal_shank_m']
    original=float(item['reason'].split()[-2])
    np.testing.assert_allclose(lower,original,rtol=0,atol=1e-12)
    cases.append(dict(z=item['z'],min_node_m=min(gap),lower_m=lower,worst_time_s=t[np.argmin(gap)],q=qs.tolist(),shank_m=gap.tolist()))
best=max(cases,key=lambda x:x['lower_m'])
assert best['min_node_m'] < 0
s=np.load(folder/'physical.npz')['samples']
dense_t=s[:,0]-s[0,0]
origin=s[0,0]
decs=read('D_DECISIONS.json')
trace=read('D_TRACE.json')
receipts=read('receipts.json')[1:]
authority=read('authority.json')
assert authority['revoked'] and s[-1,1]==authority['active_receipt']==receipts[-1]['receipt_index']
assert all(r['supervisor_mode']=='TRACK' for r in receipts)
before=[]
for dec in decs:
    before.append(dict(at_s=dec['task_elapsed'],q_end=dec['end_q'],jerk=dec['selected'],
                       end_v=dec['end_v'],end_a=dec['end_a'],lower_m=dec['model_gap_lower_m']['distal_shank_m']))
result=dict(rejected=row, accepted_before=before, sampled=cases, best=best,
            reference_at_failure={k:float(z[0]) for k,z in env.margins(q).items()},
            estimate_at_failure={k:float(z[0]) for k,z in env.margins(np.array(row['observed'][0])).items()},
            physical_at_failure=dict(zip(np.load(folder/'physical.npz')['parts'],s[-1,2:7])),
            fast_min={k:min(r['min_sampled_gap_m'][k] for r in read('fast.json')) for k in env.margins(q)},
            last_write=receipts[-1]['receipt_index'],epoch=origin,time_s=dense_t[-1],authority=authority['reason'])
# Every accepted command has an aligned physical endpoint at +5 ms.
fast=read('fast.json')
outcomes=s[20::20]
assert len(fast)==len(outcomes)
np.testing.assert_allclose(outcomes[:,0], np.array([r['time'] for r in fast])+.005,rtol=0,atol=1e-10)
dq=np.array([r['predicted_q'] for r in fast])-outcomes[:,25:27]
dw=np.array([r['predicted_wrench'] for r in fast])-outcomes[:,31:37]
result['finite_window_errors']=dict(n=len(outcomes),peak_abs_q_rad=np.max(np.abs(dq),axis=0).tolist(),
    peak_force_vector_error_N=float(np.max(np.linalg.norm(dw[:,:3],axis=1))),
    peak_moment_vector_error_Nm=float(np.max(np.linalg.norm(dw[:,3:],axis=1))))
import pstats
stats=pstats.Stats(str(folder/'task.prof')).stats
result['profile_inclusive_ms']={f'{Path(f).stem}.{k}':dict(calls=v[1],cumulative_ms=v[3]*1000)
    for (f,l,k),v in stats.items() if (Path(f).stem,k) in {
        ('physical_candidate','gap_bounds'),('physical_candidate','inspect_candidate'),
        ('light_policy','components'),('_minimize','minimize'),('light_packet','verify_motion')}}
(folder/'first_failure.json').write_text(json.dumps(result,indent=1,allow_nan=False))
fig,axes=plt.subplots(3,1,figsize=(8,7.4),sharex=True,layout='constrained')
for i,ax in enumerate(axes[:2]):
    ax.plot(dense_t,np.rad2deg(s[:,25+i]),label='MuJoCo joint',color='#174a68')
    ax.plot([r['start_physics_s']-origin for r in receipts],np.rad2deg([r['q_ref_rad'][i] for r in receipts]),'.',label='Written waypoint (5 ms)',color='#de783b')
    ax.scatter([r['task_elapsed']+.05 for r in decs],np.rad2deg([r['end_q'][i] for r in decs]),facecolors='none',edgecolors='#613e81',label='Accepted segment endpoint')
    ax.set_ylabel(('Hip','Knee')[i]+' (deg)')
axes[0].legend(fontsize=8,loc='upper left')
axes[2].plot(dense_t,np.linalg.norm(s[:,31:34],axis=1),color='#174a68')
axes[2].set_ylabel('Cuff force (N)')
axes[2].set_xlabel('Time since TASK handoff (s)')
for ax in axes:
    ax.axvline(dense_t[-1],color='#a84242',ls='--',lw=1)
    ax.grid(axis='y',alpha=.23)
fig.suptitle('Nominal C3  |  OUTBOUND through first rejected decision')
fig.savefig(folder/'trajectory.png',dpi=155)
print('Best candidate',best['z'],'raw, lower (m)',best['min_node_m'],best['lower_m'])

