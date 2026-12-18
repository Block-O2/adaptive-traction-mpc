"""Frozen counterexample. All counterfactuals here are reference-only diagnostics."""
from fractions import Fraction as F
from pathlib import Path
import json
import pickle
import sys
import hashlib

import numpy as np

root = Path(__file__).resolve().parent
sys.path[:0] = [str(root/'runtime/controller'),str(root/'runtime')]
import baseline
from frozen_commissioning import INPUTS, INPUT_SHA
from terminal_room import AxisRoom,h,phi
from normal_reference import normal_schedule, fork_values
from light_packet import verify_motion
from physical_candidate import gap_bounds
from r1_motion import feasible_range

source = INPUTS.read_bytes()
assert hashlib.sha256(source).hexdigest() == INPUT_SHA
context = pickle.loads(pickle.loads(source)[0])
limits = context['limits']
env = context['scheduler'].clearance_evaluator.envelope
g = env.geometry
H = float(h)
A,V = limits.acceleration,limits.velocity
repro = root/'evidence/runs/reproduced'
frozen = root.with_name('engineering_repair_r2_n')/'evidence/runs/nominal_c3'
read=lambda p:json.loads(p.read_bytes())
rows=read(repro/'plans.json')

def path_at(x, jerk):
    return normal_schedule(x,jerk,None)

def ranges(x, row):
    q,v,a=np.array(x,float)
    lo,hi=feasible_range(q,v,a,V,A,np.array(row['rom']))
    return [AxisRoom(*args) for args in zip(*x,row['goal'],A,[1,1],
        context['scheduler'].spec.joint_angle_completion_tolerance_rad,lo,hi,V,row['rom'],row['held'])]

def point(x,t,j):
    q,v,a=np.array(x,float)
    t=np.array(t)[...,None]
    return q+t*(v+t*(a/2+t*np.asarray(j,float)/6))

def calibrated(x,j,t):
    return env.margins(point(x,t,j))['distal_shank_m']

def sign_proof(q,span):
    # Every directed, velocity-bounded reference is inside this box.
    lo=np.array(q,float)
    hi=lo+V*span
    alpha=np.arctan2(g.plane_x_world[2],g.plane_z_world[2])
    R=np.hypot(g.plane_x_world[2],g.plane_z_world[2])
    angles=np.array([[lo[0],hi[0]],[lo[0]-hi[1],hi[0]-lo[1]]])+alpha
    assert np.max(abs(angles))<np.pi/2 and angles[1,1]<0
    min_cos=R*np.cos(np.max(abs(angles),axis=1))
    return dict(q_range=np.stack([lo,hi]).tolist(),tilted_angles=angles.tolist(),radius=R,
        hip_derivative_at_least=g.thigh_length_m*min_cos[0]+env.shank_length_upper_m*min_cos[1],
        knee_derivative_at_most=-env.shank_length_upper_m*min_cos[1])

def main():
    old=read(frozen/'plans.json')
    assert len(old)==len(rows)==6
    for left,right in zip(rows,old):
        for k in ('reference','observed','residual','lo','hi','selected','cost','ra','rj','pred','progress','rejected'):
            assert left.get(k)==right.get(k), k
    assert np.array_equal(np.load(repro/'physical.npz')['samples'],np.load(frozen/'physical.npz')['samples'])
    x=tuple(tuple(map(F,r)) for r in rows[0]['reference'])
    forks=[]
    for row in rows:
        forks.append(x)
        np.testing.assert_array_equal(np.array(x,float), row['reference'])
        if row['selected'] is not None:
            j=[r.jerk(z) for r,z in zip(ranges(x,row),row['z'])]
            x=fork_values(path_at(x,j).sample(H))
    last=rows[-1]
    rooms=ranges(x,last)
    # Raw acceleration rectangle. At these two extrema the velocity, travel
    # and all terminal caps are nonbinding (apart from tangential rest viability).
    box=[[(-F(A[i])-x[2][i])/h,(F(A[i])-x[2][i])/h] for i in range(2)]
    axis_proofs=[]
    for i,(r,(low,high)) in enumerate(zip(rooms,box)):
        assert r.jerk(r.lo)==low and r.jerk(r.hi)==high and r.allows(low) and r.allows(high)
        # On this particular fork s1=s0+b >= 0 for the whole rectangle.
        # Bound distance() on its entire positive-s branch with monotone phi.
        amin,amax=-r.A,r.A
        s_low,s_high=r.s+amin,r.s+amax
        v_low,v_high=h*(r.s+amin/2),h*(r.s+amax/2)
        assert s_low>=0 and v_low>0 and v_high+h*amax/2<=r.V
        travel=h*h*(r.s+(amax-r.a)/6)
        braking=h*h*(phi(s_high,r.A)-amin/6)
        assert travel+braking<r.room
        assert v_low+F(.035)*amin/2>=0
        assert v_high*v_high<=2*r.A*(r.room-travel)
        axis_proofs.append(dict(s1_low=float(s_low),v1_low=float(v_low),v1_high=float(v_high),
            future_peak_speed_upper=float(v_high+h*amax/2),travel_plus_braking_upper=float(travel+braking),
            distance_available=float(r.room)))
    # Establish the kinematic filters over the full per-axis interval. Velocity
    # and position are affine in j for each fixed t. R1.2 AxisRoom intersects
    # the monotone sides of its per-axis braking-distance sublevel set.
    for j in zip(*box):
        p=path_at(x,j)
        verify_motion(p,limits,np.ones(2))
        end=p.sample(H)
        d=np.array(last['goal'])-end.q_rad
        assert np.all(end.dq_rad_s+.035*end.ddq_rad_s2/2>=0)
        assert np.all(d>0) and np.all(end.dq_rad_s**2<=2*A*d)
    best=[box[0][1],box[1][0]]
    assert best==[0,0]
    proof=sign_proof(x[0],H)
    dense=np.linspace(0,H,10001)
    y=calibrated(x,best,dense)
    lower=gap_bounds(env,point(x,dense,best),V,A,dense[1])['distal_shank_m']
    coarse=calibrated(x,best,np.linspace(0,H,11))
    best11=gap_bounds(env,point(x,np.linspace(0,H,11),best),V,A,.005)['distal_shank_m']
    assert lower<=min(y)<-0.001 and abs(max(float(r['reason'].split()[-2]) for r in last['rejected'])-best11)<1e-12
    # Starting at .200, even allowing the entire acceleration rectangle on
    # both adjacent intervals attains its pointwise best at the same two
    # endpoint accelerations. Positive integral weights preserve this order.
    sign5=sign_proof(forks[4][0],2*H)
    assert list(x[2])==[F(A[0]),-F(A[1])]
    # Starting at .150, exhibit a legal local alternative through the failed
    # interval. A finite positive witness suffices for existence; no later
    # stage is planned and none of these diagnostic choices reach a Writer.
    alt=forks[3]
    witness=[]
    for k in range(3):
        b=[F(A[0]),F(0)]
        j=[(bi-ai)/h for bi,ai in zip(b,alt[2])]
        r=ranges(alt,rows[3])
        assert all(rr.allows(jj) for rr,jj in zip(r,j))
        path=path_at(alt,j)
        verify_motion(path,limits,np.ones(2))
        end=path.sample(H)
        assert np.all(end.dq_rad_s+.035*end.ddq_rad_s2/2>=0)
        assert np.all(end.dq_rad_s**2<=2*A*(np.array(last['goal'])-end.q_rad))
        positions=point(alt,np.linspace(0,H,11),j)
        assert np.all(positions>=np.array(last['rom'])[:,0]) and np.all(positions<=np.array(last['rom'])[:,1])
        bounds=gap_bounds(env,positions,V,A,.005)
        assert min(bounds.values())>=0
        witness.append(dict(j=list(map(float,j)),end_q=end.q_rad.tolist(),bounds=bounds))
        alt=fork_values(end)
    out=dict(reproduced_equal=True, actions=rows, full_kinematic_jerk_box=np.asarray(box,float).tolist(),
        exact_jerk_box=[[str(j) for j in axis] for axis in box],
        sign_proof=proof,axis_proofs=axis_proofs,best_jerk=[0,0], max_min_11node_m=min(coarse),max_min_lower11_m=best11,
        max_continuous_min_bracket_m=[lower,min(y)],minimizing_sample_s=dense[np.argmin(y)],
        best_start_m=coarse[0], best_end_m=coarse[-1],geometry=dict(px=g.plane_x_world[2],pz=g.plane_z_world[2],
            thigh_m=g.thigh_length_m,shank_upper_m=env.shank_length_upper_m),
        two_tick_sign_proof=sign5, latest_alternative_s=.15, alternative_reference_only=witness)
    (root/'evidence/continuous_domain.json').write_text(json.dumps(out,indent=2,allow_nan=False))
    print('FULL DOMAIN',out['full_kinematic_jerk_box'],proof,'BEST',lower,min(y),best11,'ALTERNATIVE',witness)

if __name__=='__main__':main()

