"""Read the terminated run. Evaluate one analytic corner without calling a writer."""
from collections import Counter
from pathlib import Path
import hashlib
import json
import pstats
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

from gate_n3 import (A,H,ctx,sg,goal,spec,limits,root,n2,part,rt,components,read,
                     replay,corner,path_check,normal_schedule,fork_values,h,archive)
from physical_candidate import inspect_candidate

folder=root/'evidence/runs/nominal_n3'
plans=read(folder/'plans.json')
prior=read(archive)
checked=read(folder/'verified.json')
auth=read(folder/'authority.json')
assert auth['revoked'] and not auth['limit_violations'] and not auth['warnings']
assert not any(read(root/'evidence/measurements/nominal_n3/identifier_calls.json').values())
assert checked['result']['reason']=='NO_ADMISSIBLE_NORMAL_CANDIDATE'
change=[i for i,(a,b) in enumerate(zip(plans,prior)) if a['selected']!=b['selected']]
assert change==[27]
row=plans[-1]
x=replay(plans)[-1]
b=corner(x,row)
motion=path_check(x,row,b)
origin=fork_values(x)
cmd=[(bi-ai)/h for bi,ai in zip(b,origin[2])]
z=np.array(cmd,float)*H/A
cost,force,ra,rj,rp,w=components(z,x=x,sign=sg,hard_accel=A,span=abs(goal-spec.start_return_target_rad),
                                  model=ctx['belief'].human_model(),residual=np.array(row['residual']),arm='C3')
cand=rt._candidate('r1_local',ctx['task_phase'],goal,np.zeros(2),spec)
p=normal_schedule(origin,cmd,cand)
# Full current producer preconditions beyond path_check's axis tests.
assert any(p.sample(H).dq_rad_s) and np.all(goal-p.sample(H).q_rad>=0)
pkt,details=inspect_candidate(p,ctx['scheduler'],ctx['belief'],limits,sg,row['source'],w[0],force[0])
assert details['end_state_geometry']['margin_m']>=0 and min(details['model_gap_lower_m'].values())>=0
last_pool=np.array(row['objective_pool']['z'])
assert not np.any(np.all(last_pool==z,axis=1))
reasons=Counter(r['reason'].split(' lower ')[0] for r in row['rejected'])
best=max(tr['current_lower_m'][part] for tr in row['geometry_trials'])
assert best<0 and len(last_pool)==sum(reasons.values())
refined_reason=next(r['reason'] for r in row['rejected'] if r['z']==row['refined'])
accepted_knee=sorted(set(r['z'][1] for r in row['rejected'] if r['reason']!='release_reversal'))
stats=pstats.Stats(str(folder/'task.prof')).stats
watch={('local_shank','shank_state'),('local_shank','reachable_axis'),('local_shank','reachable_box'),
       ('light_policy','components'),('physical_candidate','inspect_candidate'),('_minimize','minimize')}
timing={Path(f).stem+'.'+k:dict(calls=val[1],inclusive_ms=val[3]*1000,exclusive_ms=val[2]*1000)
        for (f,_,k),val in stats.items() if (Path(f).stem,k) in watch}
out=dict(first_changed_decision=change[0],reference=row['reference'],observed=row['observed'],
         current_state=row['start_state_geometry'],last_receipt=auth['active_receipt'],
         reason=checked['result']['reason'],rejections=reasons,total_checked=len(last_pool),
         best_tested_certificate_m=best,best_attainable=motion,complete_admission=details,
         corner_z=z.tolist(),corner_digest=pkt.normal.digest,corner_raised_to_writer=False,
         corner_objective=dict(J=cost[0],F_mean=force[0],Ra=ra[0],Rj=rj[0],Rp=rp[0]),
         nearest_release_legal_knee_label=min(accepted_knee),hip_labels=np.unique(last_pool[:,0]).tolist(),
         knee_labels=np.unique(last_pool[:,1]).tolist(),refined=row['refined'],refined_rejection=refined_reason,
         timing=timing)
(folder/'first_failure.json').write_text(json.dumps(out,indent=2,allow_nan=False))
# Cite archived production/consumption evidence without exercising either lane.
pilot=Path('/data/evidence/single_layer_force_mpc_v01_pilot5')
paths=[pilot/'S/measurements/sci_full_C3_0/execution.json',pilot/'S/runs/sci_full_C3_0/D_RESULT.json',
       pilot/'E/measurements/host_E_0_1/execution.json',pilot/'E/measurements/host_E_0_1/provider.json',
       pilot/'E/measurements/host_E_0_2/provider.json']
for lane,name in [('S','controller/light_policy.py'),('E','controller/light_policy.py'),('S','optimize.py'),
                  ('E','optimize.py'),('S','controller/light_drive.py'),('E','reference43.py')]:
    paths.append(root.with_name('single_layer_force_mpc_v01_pilot5')/lane/name)
release=dict(paths={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
             events={str(p):[r for r in read(p) if r['event']=='release'] for p in paths if p.name=='provider.json'},
             independent_counterexample=read(root/'evidence/gate_n3_a.json')['without_release'])
(root/'evidence/release_audit.json').write_text(json.dumps(release,indent=2))
s=np.load(folder/'physical.npz')['samples']
t=s[:,0]-s[0,0]
receipts=read(folder/'receipts.json')[1:]
ts=[r['start_physics_s']-s[0,0] for r in receipts]
fig,axes=plt.subplots(2,2,figsize=(10,6.7),layout='constrained')
for i,ax in enumerate(axes[0]):
    ax.plot(t,np.degrees(s[:,25+i]),color='#15586b',label='Measured')
    ax.plot(ts,np.degrees([r['q_ref_rad'][i] for r in receipts]),'.',ms=2.4,color='#c45e28',label='Written waypoint')
    ax.set_ylabel(('Hip','Knee')[i]+' angle (deg)')
axes[1,0].plot(t,np.linalg.norm(s[:,31:34],axis=1),color='#15586b',label='Measured cuff force')
axes[1,0].set_ylabel('Force (N)')
ax=axes[1,1]
ax.plot(t,1000*s[:,3],color='#15586b',label='Measured shank gap')
for k,label in [('g_m','Reference gap'),('margin_m','State margin')]:
    ax.plot([r['task_elapsed'] for r in plans],[1000*r['start_state_geometry'][k] for r in plans],'.-',ms=3,label=label)
ax.set_ylabel('Clearance (mm)')
for ax in axes.flat:
    ax.set_xlabel('OUTBOUND time (s)')
    ax.axvline(1.35,ls=':',lw=.9,color='#777')
    ax.grid(axis='y',alpha=.22)
    ax.legend(fontsize=8)
fig.suptitle('Nominal C3  |  Measurements up to revocation at 1.400 s')
fig.savefig(folder/'trajectory.png',dpi=150)
print('Complete off-grid admission:',out['corner_z'],details)
print('Pool best, refined reason:',best,refined_reason)

