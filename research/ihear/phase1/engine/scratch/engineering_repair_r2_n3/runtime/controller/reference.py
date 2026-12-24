"""Exact 40 ms force-aware action followed by a separately certified D completion."""
from dataclasses import replace
from fractions import Fraction as F
from time import perf_counter
import numpy as np
from phase_coordinates import State, Phase
from exact_runtime_reference import ExactPiece, ExactPlan, ExactSchedule, derivative, eval_poly, certify_motion
from reference_kernel import rational_add, rational_integral
from shared_tail import SharedCompletion
completion=SharedCompletion()
from event_coverage import certificate,prepare_events
from traction_mpc_stage5.task import at_goal
from traction_mpc_stage5.full3d_adaptive_integration_v1.terminal_reference import in_original_terminal_box
C=F(.040)

def build(x,jerk,inc,limits,*,hold_axis=None,family=None,endpoint=None):
    goal=(inc.sample(inc.duration_s).q_rad if endpoint is None else np.asarray(endpoint)).copy()
    if hold_axis is not None: goal[hold_axis]=x.q_rad[hold_axis]
    sign=np.where(inc.candidate.phase.value=='RETURN',-np.ones(2),np.ones(2))
    # Same signed coordinates throughout, also on an axis already at its goal.
    coords=Phase(x.q_rad,x.q_rad+sign)
    rows=[]
    for i in range(2):
        v,a,j=map(F,map(float,(sign[i]*x.dq_rad_s[i],sign[i]*x.ddq_rad_s2[i],sign[i]*jerk[i])))
        rows.append((F(0),C*v,C*C*a/2,C**3*j/6))
    prefix=ExactPiece(float(C),tuple(rows))
    # Exact linear acceleration recovery wholly AFTER the committed interval.
    T=F(.035)
    ramp=[]
    for c in rows:
        q=sum(c);v=eval_poly(derivative(c,1),F(1))/C;a=eval_poly(derivative(c,2),F(1))/C**2
        ramp.append((q,T*v,T*T*a/2,-T*T*a/6))
    bridge=ExactPiece(float(T),tuple(ramp))
    end=bridge.sample(float(T))
    from types import SimpleNamespace
    tail=completion(bridge,end,SimpleNamespace(length=sign*(goal-x.q_rad)),limits)
    if family=='common' or (family is None and inc.candidate.phase.value=='OUTBOUND'):
        from continuous_completion import bernstein
        T=sum(p.exact_duration for p in tail)
        rows=[]
        for i,c in enumerate(bridge.coefficients):
            q=sum(c); v=eval_poly(derivative(c,1),F(1))/bridge.exact_duration
            interior=3*(F(float(sign[i]*(goal[i]-x.q_rad[i])))-q)/T-v
            if interior<0:raise ValueError('COMMON_HORIZON_NEGATIVE_VELOCITY')
            vel=bernstein([v,v,interior,interior,F(0),F(0)])
            rows.append(tuple(rational_add([q],[T*z for z in rational_integral(vel)])))
        tail=(ExactPiece(float(T),tuple(rows),T),)
    plan=ExactPlan((prefix,bridge,*tail))
    return ExactSchedule(plan,coords,replace(inc.candidate,label='pilot2_commit_and_D_completion',q_waypoint_rad=goal),version='pilot2_exact_jerk_and_completion_v1')

def qualified(s,sch,b,offset,elapsed,epoch,log):
    begin=perf_counter()
    cert=certificate(s,sch,b,offset)
    nominal=certify_motion(s,sch,b)
    end=s.sample(s.duration_s)
    terminal=bool(in_original_terminal_box(sch.spec,end.q_rad,s.candidate.phase_goal_rad) and at_goal(sch.spec,end.q_rad,end.dq_rad_s,s.candidate.phase_goal_rad) and np.all(end.dq_rad_s==0) and np.all(end.ddq_rad_s2==0))
    log.update(normal_ms=1000*(perf_counter()-begin),terminal=terminal,certificate=cert,nominal=nominal,digest=s.digest)
    if not (cert['feasible'] and nominal['accepted'] and terminal):
        raise ValueError('NORMAL_COMPLETION_REJECTED')
    begin=perf_counter()
    try:
        cov=prepare_events(s,sch,b,offset,elapsed,epoch,through_s=.100)
        cov.validate(s,cov.key,offset,epoch)
        log['events']=[dict(t=e.fork_s,digest=e.schedule.digest,certificate=e.certificate) for e in cov.events]
        return cov
    finally:log['stop_ms']=1000*(perf_counter()-begin)




def forecast_segment(s,H):
    """Same constant jerk and actual initial jet, reparameterized to full H."""
    T=F(float(H))
    c=s.plan.pieces[0]
    rows=tuple(tuple(x*(T/C)**k for k,x in enumerate(co)) for co in c.coefficients)
    return replace(s,plan=ExactPlan((ExactPiece(float(T),rows),)))

def certify_forecast(s,H,sch,b,offset):
    proposed=forecast_segment(s,H)
    cert=certificate(proposed,sch,b,offset)
    nominal=certify_motion(proposed,sch,b)
    if not cert['feasible'] or not nominal['accepted']:
        bounds=[(r['axis'],r['quantity'],r['status']) for check in (cert['motion'],nominal) for r in check['rows'] if r['status']!='CERTIFIED']
        raise ValueError('FORECAST_REJECTED '+str((bounds,cert['geometry']['status'],cert['shifted_geometry']['status'],cert['mechanics']['feasible'],cert['motion']['joint_progress'])))
    return proposed.digest
