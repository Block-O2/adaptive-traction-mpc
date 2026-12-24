"""Forecast only: held prefix jerk, certified acceleration release, then coast."""
from fractions import Fraction as F
import numpy as np
from dataclasses import replace
from exact_runtime_reference import ExactPiece, ExactPlan, derivative, eval_poly, certify_motion
from event_coverage import certificate
COMMIT=.04
RELEASE=.035
HORIZON=.12
TICKS=np.arange(24)*.005
def preview(x,j,t=TICKS):
    t=t[None,:,None]
    t0=np.minimum(t,COMMIT)
    a0=x.ddq_rad_s2;v0=x.dq_rad_s;j=j[:,None,:]
    q=x.q_rad+t0*(v0+t0*(a0/2+t0*j/6))
    v=v0+t0*(a0+t0*j/2)
    a=a0+t0*j
    r=np.clip(t-COMMIT,0,RELEASE)
    q=q+r*(v+r*a*(.5-r/(6*RELEASE)))
    v=v+a*r*(1-r/(2*RELEASE))
    q=q+np.maximum(t-COMMIT-RELEASE,0)*v
    return q,v,a*(1-r/RELEASE)
def certify_preview(s,sch,belief,offset):
    prefix,bridge=s.plan.pieces[:2]
    D=F(HORIZON)-prefix.exact_duration-bridge.exact_duration
    rows=[]
    for c in bridge.coefficients:
        assert eval_poly(derivative(c,2),F(1))==0
        v=eval_poly(derivative(c,1),F(1))/bridge.exact_duration
        rows.append((sum(c),D*v))
    probe=replace(s,plan=ExactPlan((prefix,bridge,ExactPiece(float(D),tuple(rows),D))))
    proof=certificate(probe,sch,belief,offset)
    if not proof['feasible'] or not certify_motion(probe,sch,belief)['accepted']:
        raise ValueError('PREVIEW_CONTINUATION_REJECTED')
    return probe.digest

