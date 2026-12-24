"""Pure causal proposal contract. The native planner always owns execution."""
from common import rt,np
from dataclasses import replace
import pickle,signal,time
from traction_mpc_stage5.full3d_adaptive_integration_v1.safe_fallback import prepare_decision

def feature(e):
    return dict(label=e.label,delta=e.proposed_delta_q_rad.tolist(),target=e.target_q_rad.tolist(),
                feasible=bool(e.feasible),reason=e.rejection_reason,model_cost=e.total_cost,
                planned_duration=None if not e.feasible else float(e.schedule.duration_s))

def preview(payload,i,measured):
    adaptive,kw=pickle.loads(payload)
    p=adaptive.planner
    prev=p.previous_executed_delta_q_rad.tolist()
    d=adaptive.decide(**kw)
    return dict(index=i,phase=d.phase.value,elapsed=d.phase_elapsed_s,remaining=d.phase_remaining_s,
                estimated_q_dq=d.deployable_state.tolist(),request_q_dq=d.reference_state.tolist(),
                previous_delta=prev,greedy=d.executed.label,candidates=list(map(feature,d.evaluations)),
                beta=np.asarray(kw['belief'].beta).tolist(),belief_sequence=int(kw['belief'].sequence),**measured)

class Suggestion(rt.TerminalSetHumanWaypointPlannerV1):
    """Only instantiated on the disposable serialized scheduler copy."""
    def decide(self,**kw):
        prev=self.previous_executed_delta_q_rad.copy()
        base=super().decide(**kw)
        a=self.suggestion
        if 'label' in a:
            alt=next(e for e in base.evaluations if e.label==a['label'] and e.feasible)
            pool=base.evaluations
        else:
            self.previous_executed_delta_q_rad=prev
            state=np.asarray(kw['current_deployable_state'])
            ref=np.asarray(kw['current_reference_state'])
            alt=self._evaluate(label='bl0_dq',state=state,reference_state=ref,phase=kw['phase'],
                phase_elapsed_s=kw['phase_elapsed_s'],phase_remaining_s=kw['phase_remaining_s'],
                action=base.executed.target_q_rad+np.asarray(a['rad'])-state[:2],
                execution_feasibility_checker=kw['execution_feasibility_checker'],
                value_state_or_belief=kw['value_state_or_belief'],candidate_value_evaluator=kw['candidate_value_evaluator'])
            if not alt.feasible:raise ValueError('native:'+str(alt.rejection_reason))
            pool=base.evaluations+(alt,)
        self.previous_executed_delta_q_rad=alt.proposed_delta_q_rad.copy()
        return replace(base,executed=alt,selection_mode='BL0_'+a['kind'],evaluations=pool)

def admission(payload,obs,act,record):
    # A rejected proposal never replaces the original payload.
    if not isinstance(act,dict):raise ValueError('schema')
    kind=act['kind']
    if kind=='B':return payload,'B'
    pool={e['label']:e for e in obs['candidates'] if e['feasible']}
    if kind=='value':
        v=act['offsets']
        if set(v)!=set(pool) or not all(type(x) in (float,int) and np.isfinite(x) and abs(x)<=10 for x in v.values()):
            raise ValueError('invalid value map')
        order=sorted(pool,key=lambda k:(pool[k]['model_cost']+v[k],k))
        record['rerank']=order
        choice=dict(kind=kind,label=order[0])
    elif kind=='select':
        if act['label'] not in pool:raise ValueError('not in admissible pool')
        choice=dict(kind=kind,label=act['label'])
    elif kind=='position':
        r=np.asarray(act['deg'],float)
        if r.shape!=(2,) or not np.isfinite(r).all() or max(abs(r))>2.5:raise ValueError('invalid residual')
        if not np.any(r):return payload,'neutral'
        if obs['phase']=='HOLD':raise ValueError('HOLD frozen')
        target=np.asarray(pool[obs['greedy']]['target'])+np.radians(r)
        if np.any(target<np.radians([5.,10.])) or np.any(target>np.radians([120.,120.])):
            raise ValueError('target outside registered stroke')
        choice=dict(kind=kind,rad=np.radians(r).tolist())
    else:raise ValueError('unknown proposal')
    if choice.get('label')==obs['greedy']:return payload,'neutral'
    adaptive,kw=pickle.loads(payload)
    adaptive.planner.__class__=Suggestion
    adaptive.planner.suggestion=choice
    proposed=pickle.dumps((adaptive,kw),protocol=pickle.HIGHEST_PROTOCOL)
    # A dry full native evaluation, including escape. The actual worker will
    # repeat this, with the normal receipt, splice and activation gates intact.
    d=adaptive.decide(**kw)
    if adaptive.planner.safe_fallback_enabled:prepare_decision(d,adaptive.planner,kw['belief'])
    record['certified']=feature(d.executed)
    return proposed,'certified'

def bounded(fn,obs,seconds=.05):
    # Trusted finite CPU callbacks on owner main thread, never an untrusted plugin.
    def expired(*_):raise TimeoutError('proposal budget')
    old=signal.signal(signal.SIGALRM,expired)
    signal.setitimer(signal.ITIMER_REAL,seconds)
    try:
        t=time.monotonic()
        act=fn(obs)
        if time.monotonic()-t>=seconds:raise TimeoutError('late')
        return act
    finally:
        signal.setitimer(signal.ITIMER_REAL,0)
        signal.signal(signal.SIGALRM,old)

def policy(key,o):
    pool=[e['label'] for e in o['candidates'] if e['feasible']]
    if key=='bad':return dict(kind='select',label='absent')
    if key=='nan':return dict(kind='position',deg=[np.nan,0])
    if key=='exception':raise ValueError('scripted callback error')
    if key=='timeout':time.sleep(.2)
    if key=='outside':return dict(kind='position',deg=[2.5,2.5])
    if key=='zero':return dict(kind='position',deg=[0,0])
    if key in ('plus','minus','fixed'):
        r=[1.15,-1.10] if key=='plus' else [-1.15,1.10] if key=='minus' else [0,-.3]
        return dict(kind='position',deg=r)
    if key.startswith('pick'):return dict(kind='select',label=o['phase'].lower()+'_dq_'+key[-2:])
    if key in ('neutral','v09'):
        return dict(kind='value',offsets={k:(-.2 if key=='v09' and k.endswith('_09') else 0.) for k in pool})
    if key!='B':raise ValueError(key)
    return dict(kind='B')

