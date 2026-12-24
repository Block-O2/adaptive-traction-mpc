"""Post-run reduction only. No commands are proposed to a plant."""
from collections import Counter
from fractions import Fraction as F
from pathlib import Path
import json,pstats,sys
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

from gate_a import root,old,env,ctx,limits,rom,V,A,sample,reference
from normal_reference import normal_schedule,fork_values
from terminal_room import AxisRoom,h
from r1_motion import feasible_range
from light_packet import verify_motion
from physical_candidate import gap_bounds,inspect_candidate
from light_policy import components
from period44 import H,DT
from local_shank import shank_state

folder=root/'evidence/runs/nominal_n2'
read=lambda p:json.loads(p.read_bytes())
plans=read(folder/'plans.json')
sign=np.ones(2)
spec=ctx['scheduler'].spec
va=read(folder/'verified.json')
assert va['result']['reason']=='NO_ADMISSIBLE_NORMAL_CANDIDATE'
x=tuple(tuple(map(F,row)) for row in plans[0]['reference'])
origin_150=None
def rooms_for(x,row):
    q,v,a=np.array(x,float)
    lo,hi=feasible_range(q,v,a,V,A,rom)
    return [AxisRoom(*params) for params in zip(*x,row['goal'],A,sign,
        spec.joint_angle_completion_tolerance_rad,lo,hi,V,rom,row['held'])]

for n,row in enumerate(plans):
    assert row['phase']=='OUTBOUND'
    np.testing.assert_array_equal(np.array(x,float),row['reference'])
    if n==3:origin_150=x
    rooms=rooms_for(x,row)
    if row['selected'] is None:break
    cmd=[room.jerk(z) for room,z in zip(rooms,row['z'])]
    x=fork_values(normal_schedule(x,cmd,None).sample(H))
q,v,a=x
release=- (2*v[1]+h*a[1])/(h+F(.035))
b=[F(A[0]),release]
jerk=[(end-start)/h for start,end in zip(a,b)]
assert all(r.allows(j) for r,j in zip(rooms,jerk))
assert all(r.jerk(r.lo)<=j<=r.jerk(r.hi) for r,j in zip(rooms,jerk))
path=normal_schedule(x,jerk,None)
verify_motion(path,limits,sign)
end=path.sample(H)
qe,ve,ae=fork_values(end)
assert ve[1]+F(.035)*ae[1]/2==0
assert np.all(end.dq_rad_s**2<=2*A*(np.array(row['goal'])-end.q_rad))
def poses(t):
    t=np.array(t)[:,None]
    return np.array(q,float)+t*(np.array(v,float)+t*(np.array(a,float)/2+t*np.array(jerk,float)/6))
# Check ordering over the entire one-segment reachable set.
lo=np.array(q,float)
hi=lo+V*H
angles=[lo[0],hi[0],lo[0]-hi[1],hi[0]-lo[1]]
assert max(map(abs,angles))<np.pi/2 and angles[-1]<0
coarse=poses(np.linspace(0,H,11))
dense=poses(np.linspace(0,H,10001))
shank='distal_shank_m'
direct=float(min(env.margins(coarse)[shank]))
cert=gap_bounds(env,coarse,V,A,DT)[shank]
lower=gap_bounds(env,dense,V,A,H/10000)[shank]
upper=float(min(env.margins(dense)[shank]))
assert cert<0<lower<=upper
assert not any(read(root/'evidence/measurements/nominal_n2/identifier_calls.json').values())
auth=read(folder/'authority.json')
assert auth['revoked'] and not auth['limit_violations'] and not auth['warnings']
stats=pstats.Stats(str(folder/'task.prof')).stats
timing={f'{Path(f).stem}.{k}':dict(calls=z[1],inclusive_ms=1000*z[3],exclusive_ms=1000*z[2])
        for (f,l,k),z in stats.items() if (Path(f).stem,k) in {('local_shank','shank_state'),
        ('_minimize','minimize'),('physical_candidate','inspect_candidate'),('light_policy','components')}}
state=row['start_state_geometry']
result=dict(reason=va['result']['reason'],state=state,ref=row['reference'],observed=row['observed'],
    last_receipt=auth['active_receipt'],jerk_extreme=np.array(jerk,float).tolist(),b_extreme=np.array(b,float).tolist(),
    release_cap_knee=float(release),angles=angles,raw_node_m=direct,certified_m=cert,
    raw_continuous_bracket_m=[lower,upper],deduction_m=direct-cert,grid_peak_among_checked_m=max(
        v['current_lower_m'][shank] for v in row['geometry_trials']),
    rejected=Counter(r['reason'].split(' lower ')[0] for r in row['rejected']),timing=timing)

# Check the archived geometric alternative at .150 using the original M0
# residual, then extend that single extremal adjustment to its service boundary.
initial=sample(*plans[3]['reference'])
b_alt=[F(A[0]),F(0)]
j_alt=[(b-ai)/h for b,ai in zip(b_alt,origin_150[2])]
p=normal_schedule(origin_150,j_alt,None)
z=np.asarray(j_alt,float)*H/A
val=components(z,x=initial,sign=sign,hard_accel=A,span=abs(np.array(spec.start_return_target_rad)-spec.outbound_goal_target_rad),
               model=ctx['belief'].human_model(),residual=np.array(plans[3]['residual']),arm='C3')
_,alt=inspect_candidate(p,ctx['scheduler'],ctx['belief'],limits,sign,plans[3]['source'],val[-1][0],val[1][0])
xe=p.sample(H)
after=reference(xe,np.linspace(0,H,2001))
sub=normal_schedule(fork_values(xe),[(F(s)-u)/h for s,u in zip([A[0],-A[1]],fork_values(xe)[2])],None)
verify_motion(sub,limits,sign)
assert np.all(after[0]>=rom[:,0]) and np.all(after[0]<=rom[:,1])
terminal=shank_state(sub.sample(H),env,limits,rom,sign)
bounds=gap_bounds(env,after[0],V,A,H/2000)
assert terminal['g_dot_m_s']>0 and min(bounds.values())>0
# Also check the original terminal/release constraints on this adjustment.
last=sub.sample(H)
assert np.all(last.dq_rad_s+.035*last.ddq_rad_s2/2>=0)
assert np.all(last.dq_rad_s**2<=2*A*(np.asarray(plans[3]['goal'])-last.q_rad))
r=rooms_for(fork_values(xe),plans[3])
assert all(rr.allows((F(s)-u)/h) for rr,s,u in zip(r,[A[0],-A[1]],fork_values(xe)[2]))
result['offline_alternative']=dict(current_admission=alt,quantities=terminal,
    achieved_recovery_loss_upper_m=alt['end_state_geometry']['g_m']-bounds[shank],bounds_m=bounds)
(folder/'first_failure.json').write_text(json.dumps(result,indent=2,allow_nan=False))

s=np.load(folder/'physical.npz')['samples']
t=s[:,0]-s[0,0]
rec=read(folder/'receipts.json')[1:]
ts=[r['start_physics_s']-s[0,0] for r in rec]
fig,axs=plt.subplots(2,2,figsize=(10.4,6.7),layout='constrained')
for i,ax in enumerate(axs[0]):
    ax.plot(t,np.rad2deg(s[:,25+i]),color='#175869',label='Physical joint')
    ax.plot(ts,np.rad2deg([r['q_ref_rad'][i] for r in rec]),'.',ms=2,color='#b45a2c',label='Written waypoint')
    ax.set_ylabel(('Hip','Knee')[i]+' (deg)')
axs[1,0].plot(t,np.linalg.norm(s[:,31:34],axis=1),color='#175869',label='Cuff force')
axs[1,0].set_ylabel('Force (N)')
axs[1,1].plot(t,1000*s[:,3],color='#175869',label='Physical shank gap')
for k,label in [('g_m','Reference gap'),('D_g_m','Necessary loss bound')]:
    axs[1,1].plot([r['task_elapsed'] for r in plans],[1000*r['start_state_geometry'][k] for r in plans],'.-',label=label)
axs[1,1].set_ylabel('Distance (mm)')
for ax in axs.flat:
    ax.axvline(.15,color='#777',ls=':',lw=.8)
    ax.set_xlabel('TASK time (s)')
    ax.grid(axis='y',alpha=.2)
    ax.legend(fontsize=8)
fig.suptitle('Nominal C3  |  OUTBOUND through first failed decision')
fig.savefig(folder/'trajectory.png',dpi=150)
print('release-compatible full-domain upper',direct,cert,'dense bracket',lower,upper)

