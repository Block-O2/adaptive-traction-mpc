"""Separate a legal completion endpoint from immutable task/cost coordinates.

Reuses the original v9 endpoint grid and error-ball ranking. This is a
completion-family parameter, never a menu for the two continuous u actions.
Only endpoints representable inside the original monotone progress domain
are considered by this family; this is not a new physical acceptance bound.
"""
import bootstrap
import numpy as np
from dataclasses import replace
from phase_coordinates import Phase
from native_integration import schedule
from exact_runtime_reference import convert
from traction_mpc_stage5.full3d_adaptive_integration_v1.terminal_reference import select_robust_terminal_reference,in_original_terminal_box

def endpoint_family(phase,initial,scheduler):
    selection=select_robust_terminal_reference(spec=scheduler.spec,goal=phase.goal,clearance=scheduler.clearance_evaluator,origin=phase.start)
    if 'endpoint_candidates' not in selection:return None,dict(reason='ORIGINAL_SELECTOR_NO_GRID',selection=selection)
    points=np.asarray(selection['endpoint_candidates']);radii=selection['endpoint_error_ball_rad'];ranked=sorted(range(len(points)),key=lambda i:(-radii[i],float(np.sum((points[i]-phase.goal)**2)),i))
    for i in ranked:
        q=points[i];p=phase.sign*(q-phase.start)
        if radii[i]<0 or np.any(p<initial.p) or np.any(p>phase.length):continue
        if np.any((phase.sign==0)&(q!=phase.start)):continue
        if not in_original_terminal_box(scheduler.spec,q,phase.goal):continue
        if np.array_equal(q,phase.goal):return None,dict(reason='ORIGINAL_CENTER_ALREADY_RANKED_FIRST',index=i)
        witness=Phase(phase.start,q)
        if not np.array_equal(witness.sign,phase.sign):continue
        return witness,dict(policy=selection['policy'],index=i,endpoint_rad=q,original_goal_rad=phase.goal,original_length_rad=phase.length,witness_length_rad=witness.length,original_error_ball_rad=float(radii[i]),scope='original endpoint ranking; full dynamic reference/currentoffset certification still required',cost_denominator_unchanged=True,action_dimension=2)
    return None,dict(reason='NO_REPRESENTABLE_ORIGINAL_TERMINAL_GRID_POINT')

def wrap(plan,original_phase,task_phase,witness_phase):
    s=convert(schedule(plan,original_phase,task_phase))
    return replace(s,candidate=replace(s.candidate,q_waypoint_rad=witness_phase.goal))
