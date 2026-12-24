"""Expanded B proposals on disposable RT2 snapshots only."""
import sys, os, pickle, math
from dataclasses import replace
from pathlib import Path
import numpy as np
P=Path(__file__).resolve().parent
sys.path[:0]=[str(P.parent/'bl0_v1'),str(P.parent/'bl1_v1')]
import proposal
from common import rt

def vector(s):
    return [*s.candidate.q_waypoint_rad,*s.candidate.dq_waypoint_rad_s,s.duration_s]

def boundary(s,ref):
    start=s.sample(0.)
    end=s.sample(s.duration_s)
    errors=[np.max(abs(start.q_rad-ref[:2])),np.max(abs(start.dq_rad_s-ref[2:])),
        np.max(abs(start.ddq_rad_s2)),np.max(abs(end.q_rad-s.candidate.q_waypoint_rad)),
        np.max(abs(end.dq_rad_s-s.candidate.dq_waypoint_rad_s)),np.max(abs(end.ddq_rad_s2))]
    if not np.isfinite(errors).all() or max(errors)>1.e-10:raise ValueError('boundary mismatch')
    return errors

class Expanded(rt.TerminalSetHumanWaypointPlannerV1):
    def _waypoint_terminal_velocity(self,**kw):
        v=super()._waypoint_terminal_velocity(**kw)
        if not getattr(self,'expanding',False):return v
        # Preserve zero axes, terminal rest, direction, both distance and time reserves.
        target=kw['target_q_rad']
        step=target-kw['reference_state'][:2]
        rem=self.reference_phase_goal(kw['phase'])-target
        a=np.array(self.spec.task_joint_acceleration_limit_rad_s2)*self.scheduler.reference_acceleration_fraction
        limit=np.array(self.spec.task_joint_velocity_limit_rad_s)*self.scheduler.reference_velocity_fraction
        ceiling=np.minimum.reduce([limit,np.sqrt(2*a*np.minimum(abs(step),abs(rem))),a*abs(rem)/limit])
        req=v*np.array(self.suggestion['scale'])
        actual=np.sign(v)*np.minimum(abs(req),ceiling)
        self.diag.update(v_native=v,v_proposed=req,v_ceiling=ceiling,v=actual)
        return actual
    def decide(self,**kw):
        prev=self.previous_executed_delta_q_rad.copy()
        base=super().decide(**kw)
        a=self.suggestion
        self.previous_executed_delta_q_rad=prev
        st=np.asarray(kw['current_deployable_state'])
        ref=np.asarray(kw['current_reference_state'])
        phase=kw['phase']
        goal=self.reference_phase_goal(phase)
        delta=base.executed.proposed_delta_q_rad.copy()
        self.diag={'B':vector(base.executed.schedule),'goal':goal,'ref':ref}
        if 'alpha' in a:
            rem=goal-st[:2]
            raw=np.sign(rem)*self.span_rad*np.array(a['alpha'])
            delta=np.sign(rem)*np.minimum(abs(rem),abs(raw))
            self.diag.update(raw=raw,delta=delta,clip=abs(raw)>abs(rem))
            if not np.any(abs(delta)>1e-12):raise ValueError('zero progress')
        elif 'pick' in a:
            item=next(x for x in base.evaluations if x.label==a['pick'] and x.feasible)
            delta=item.proposed_delta_q_rad.copy()
        self.diag['target']=st[:2]+delta
        def evaluate():
            item=self._evaluate(label='bl15_dq',state=st,reference_state=ref,phase=phase,
                 phase_elapsed_s=kw['phase_elapsed_s'],phase_remaining_s=kw['phase_remaining_s'],
                 action=delta,execution_feasibility_checker=kw['execution_feasibility_checker'],
                 value_state_or_belief=kw['value_state_or_belief'],candidate_value_evaluator=kw['candidate_value_evaluator'])
            if not item.feasible:raise ValueError('native:'+str(item.rejection_reason))
            return item
        self.expanding=True
        item=evaluate()
        self.diag['natural']=vector(item.schedule)
        if a['extra'] or 'ticks' in a:
            grid=self.scheduler.reference_period_s
            assert abs(grid-.005)<1e-14
            first=round(item.schedule.duration_s/grid)
            ticks=a.get('ticks',math.ceil(first*(1+a['extra'])-1e-10))
            self.diag['ticks']=ticks
            if ticks<first:raise ValueError('below native grid choice')
            # Only this copied scheduler and this evaluation. Native validation is unchanged.
            sched=self.scheduler
            assert 'plan_reference_contract' not in vars(sched)
            def exact(**args):
                return sched.plan_fixed_duration_reference_contract(**args,duration_s=ticks*grid)
            sched.plan_reference_contract=exact
            try:item=evaluate()
            finally:del sched.plan_reference_contract
            if abs(item.schedule.duration_s-ticks*grid)>1.e-12:raise ValueError('mechanics changed requested duration')
        self.expanding=False
        self.diag.update(actual=vector(item.schedule),boundary=boundary(item.schedule,ref),
             coefficients=item.schedule.coefficients,screen=item.execution_screen.get('feasible'),
             clearance=item.execution_screen.get('causal_tracking_offset_clearance',{}).get('continuous_model_clearance_lower_m'))
        self.previous_executed_delta_q_rad=item.proposed_delta_q_rad.copy()
        return replace(base,executed=item,selection_mode='BL15',evaluations=base.evaluations+(item,))

def admit(payload,obs,act,record):
    if act.get('kind')!='expanded':return proposal.admission(payload,obs,act,record)
    if obs['phase']=='HOLD':raise ValueError('frozen HOLD')
    for k,maximum in [('alpha',.2),('scale',1.875)]:
        if k=='alpha' and k not in act:continue
        x=np.asarray(act[k],float)
        if x.shape!=(2,) or not np.isfinite(x).all() or np.any(x<0) or np.any(x>maximum):
            raise ValueError('invalid '+k)
    if not 0<=act['extra']<=1 or ('ticks' in act and type(act['ticks'])!=int):raise ValueError('invalid duration')
    adaptive,kw=pickle.loads(payload)
    pl=adaptive.planner
    pl.__class__=Expanded
    pl.suggestion=act
    encoded=pickle.dumps((adaptive,kw),protocol=pickle.HIGHEST_PROTOCOL)
    try:
        d=adaptive.decide(**kw)
        if pl.safe_fallback_enabled:
            d=proposal.prepare_decision(d,pl,kw['belief'])
            pl.diag['escape']=getattr(d.executed.schedule,'safe_escape',None) is not None
    finally:record['expansion']=getattr(pl,'diag',{})
    if np.allclose(pl.diag['B'],pl.diag['actual'],rtol=0,atol=1e-12):return payload,'neutral'
    record['certified']=proposal.feature(d.executed)
    return encoded,'certified'
