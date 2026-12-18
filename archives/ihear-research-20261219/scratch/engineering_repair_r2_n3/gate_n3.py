"""Independent replay of archived actions, including exact polynomial handoffs."""
from collections import Counter
from fractions import Fraction as F
from pathlib import Path
import hashlib
import json
import numpy as np
from gate_a import root, ctx, limits, rom, env, A, V, old, sample
from normal_reference import normal_schedule, fork_values
from terminal_room import AxisRoom, RELEASE, h
from light_packet import verify_motion, Denied
from light_policy import components
from physical_candidate import PhysicalPolicy, gap_bounds
from local_shank import shank_state, NODES
from period44 import H, DT
from baseline import rt

n2 = root.with_name('engineering_repair_r2_n2')
archive = n2/'evidence/runs/nominal_n2/plans.json'
read = lambda p: json.loads(p.read_bytes())
spec = ctx['scheduler'].spec
goal = np.asarray(spec.outbound_goal_target_rad)
tol = spec.joint_angle_completion_tolerance_rad
sg = np.ones(2)
part = 'distal_shank_m'

def rooms_at(x, row, sign=sg):
    return [AxisRoom(*p) for p in zip(*fork_values(x),row['goal'],A,sign,tol,
                     *row['kinematic_bounds'],V,rom,row['held'])]

def replay(rows):
    x = sample(*rows[0]['reference'])
    states = []
    for row in rows:
        np.testing.assert_array_equal([x.q_rad,x.dq_rad_s,x.ddq_rad_s2],row['reference'])
        states.append(x)
        if row['selected'] is None:
            break
        cmd = [room.jerk(z) for room,z in zip(rooms_at(x,row),row['z'])]
        x = normal_schedule(fork_values(x),cmd,None).sample(H)
    return states

def assess(x, row):
    return shank_state(x,env,limits,rom,sg,row['goal'],tol,held=row['held'])

def context(x,row):
    return dict(ctx,x=x,observed=np.array(row['observed']),wrench=np.array(row['wrench']),
                residual=np.array(row['residual']),offset=np.array(row['offset']),
                epoch_s=row['epoch'],source=row['source'],task_elapsed=row['task_elapsed'])

def path_check(x,row,b,release=True):
    origin = fork_values(x)
    cmd = [(bi-ai)/h for bi,ai in zip(b,origin[2])]
    path = normal_schedule(origin,cmd,None)
    verify_motion(path,limits,sg)
    rooms = rooms_at(x,row)
    for r,c in zip(rooms,cmd):
        assert r.jerk(r.lo)<=c<=r.jerk(r.hi) and r.allows(c)
    q,v,a = fork_values(path.sample(H))
    assert all(u*u<=2*F(ai)*(F(gi)-qi) for u,ai,gi,qi in zip(v,A,goal,q))
    rv = [vi+RELEASE*ai/2 for vi,ai in zip(v,a)]
    assert (min(rv)>=0)==release
    def bounds(times):
        poses = np.stack([path.sample(float(t)).q_rad for t in times]) if len(times)<=11 else (
            x.q_rad+times[:,None]*(x.dq_rad_s+times[:,None]*(x.ddq_rad_s2/2+times[:,None]*np.asarray(cmd,float)/6)))
        gaps = env.margins(poses)
        return gap_bounds(env,poses,V,A,times[1]-times[0]),float(min(gaps[part]))
    cert,direct = bounds(NODES)
    dense,up = bounds(np.linspace(0,H,10001))
    # Same model and same observed M0 residual as the archived decision.
    z = np.array(cmd,float)*H/A
    val = components(z,x=x,sign=sg,hard_accel=A,span=abs(goal-spec.start_return_target_rad),
                     model=ctx['belief'].human_model(),residual=np.asarray(row['residual']),arm='C3')
    return dict(b=np.array(b,float).tolist(),jerk=np.array(cmd,float).tolist(),
                release_v=list(map(float,rv)),direct_min_m=direct,certified=cert,
                continuous_bracket_m=[dense[part],up],
                peak_N=float(np.linalg.norm(val[-1][0,:,:3],axis=1).max()),
                peak_Nm=float(np.linalg.norm(val[-1][0,:,3:],axis=1).max()))

def corner(x,row):
    rooms = rooms_at(x,row)
    _,v,a = fork_values(x)
    return [a[0]+h*rooms[0].jerk(rooms[0].hi),
            max(a[1]+h*rooms[1].jerk(rooms[1].lo),-(2*v[1]+h*a[1])/(h+RELEASE))]

if __name__=='__main__':
    early = old['actions']
    xs = replay(early)
    known = {str(i):assess(xs[i],early[i]) for i in (3,4,5)}
    assert known['4']['margin_m']<0 and known['5']['point_cap_m']<0
    x = xs[3]
    origin = fork_values(x)
    cmd = [(F(b)-a)/h for a,b in zip(origin[2],[A[0],0])]
    alt = normal_schedule(origin,cmd,None).sample(H)
    known['alternate_150_end'] = assess(alt,early[3])
    assert known['alternate_150_end']['margin_m']>0
    orig = path_check(xs[5],early[5],corner(xs[5],early[5]))
    assert orig['continuous_bracket_m'][1]<0
    rows = read(archive)
    xs = replay(rows)
    states = [assess(x,r) for x,r in zip(xs,rows)]
    x, row = xs[-1],rows[-1]
    assert abs(row['task_elapsed']-1.4)<1e-9
    extreme = corner(x,row)
    proof = path_check(x,row,extreme)
    prev = read(archive.with_name('first_failure.json'))
    assert proof['continuous_bracket_m'][0]>0
    np.testing.assert_allclose([states[-1]['node_cap_m'],proof['certified'][part]],
                               prev['certified_m'],atol=2e-16,rtol=0)
    # Without the release check this R1.2 corner has a negative release-end
    # speed, although its own full normal cubic and endpoint braking are legal.
    no_release = extreme.copy()
    room = rooms_at(x,row)[1]
    no_release[1] = fork_values(x)[2][1]+h*room.jerk(room.lo)
    reversal = path_check(x,row,no_release,release=False)
    assert min(reversal['certified'].values())>=0
    assert reversal['peak_N']<200 and reversal['peak_Nm']<60
    assert states[-2]['margin_m']>=0 and states[-1]['margin_m']<0
    p, selected = PhysicalPolicy('C3')(**context(xs[-2],rows[-2]))
    assert selected['selected']!=rows[-2]['selected']
    alt = p.normal.sample(H)
    adjustable = path_check(alt,rows[-2],corner(alt,rows[-2]))
    assert min(adjustable['certified'].values())>=0
    # Independent spot checks of the upper envelope on diverse legal cubics.
    rng = np.random.default_rng(301)
    coverage = Counter()
    worst = None
    for i in range(192):
        sign = np.full(2,1 if i%2 else -1)
        q = rng.uniform(rom[:,0],rom[:,1]) if i%3==0 else rng.uniform([.08,.15],[.2,.37])
        x = sample(q,sign*rng.random(2)*V,rng.uniform(-A,A))
        target = np.asarray(spec.outbound_goal_target_rad if i%2 else spec.start_return_target_rad)
        row = dict(goal=target,held=[False,False],kinematic_bounds=[[-2.,-2.],[2.,2.]])
        state = shank_state(x,env,limits,rom,sign,target,tol)
        coverage[state['method']]+=1
        if state['method']!='directed_state_bound':
            continue
        rooms = rooms_at(x,row,sign)
        for alpha in (0.,.25,.5,.75,1.):
            # Opposite directions and mixed corners in native directed labels.
            zs = [r.lo+w*(r.hi-r.lo) for r,w in zip(rooms,(alpha,1-alpha))]
            cmd = [r.jerk(z) for r,z in zip(rooms,zs)]
            p = normal_schedule(fork_values(x),cmd,None)
            q1,v1,a1 = fork_values(p.sample(H))
            if any(r.sign*(v+RELEASE*a/2)<0 or not r.allows(j) for r,v,a,j in zip(rooms,v1,a1,cmd)):
                continue
            try:
                verify_motion(p,limits,sign)
            except Denied:
                continue
            arr = np.stack([p.sample(t).q_rad for t in NODES])
            if np.any(arr<rom[:,0]) or np.any(arr>rom[:,1]):
                continue
            bound = gap_bounds(env,arr,V,A,DT)[part]
            diff = bound-state['node_cap_m']
            assert diff<=2e-15
            worst = max(worst,diff) if worst is not None else diff
            coverage['legal_cubics_'+str(sign[0])]+=1
    assert coverage['legal_cubics_1'] and coverage['legal_cubics_-1']
    out = dict(status='PASS',source_sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),
               early=known,early_best=orig,states=states,
               original_1400=prev['state'],corner_1400=proof,without_release=reversal,
               last_intervention_s=rows[-2]['task_elapsed'],old_action=rows[-2]['selected'],
               alternative=selected,alternative_local_continuation=adjustable,
               coverage=coverage,max_sample_excess_m=worst)
    (root/'evidence/gate_n3_a.json').write_text(json.dumps(out,default=rt._jsonable,indent=1,allow_nan=False))
    print('PASS 250/200/150, 1400, intervention',rows[-2]['task_elapsed'],'alternative',selected['selected'],coverage)

