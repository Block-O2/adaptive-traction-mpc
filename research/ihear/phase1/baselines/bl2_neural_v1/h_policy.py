"""Event policy for an independent A1-C / A2-V diagnostic. Inference uses no critic."""
import numpy as np
from infer_n import Policy
from time import perf_counter_ns as ns
SPAN=np.radians([115.,110.])
SCALE=np.array([2,2,.8,1.3,2,2,.8,1.3,.41,.41,.41,.41,2,1,1,10,2,2,
    2,.4,.5,40,10,15,15,2,2,6,6,100,100,100,12,12,12,.01],'f')
def observe(o):
    state=np.asarray(o['estimated_q_dq'])
    b=next(c for c in o['candidates'] if c['label']==o['greedy'] and c['feasible'])
    go=o['phase']=='OUTBOUND'
    goal=np.radians([120.,120.] if go else [5.,10.])
    obs=np.r_[state,o['request_q_dq'],o['previous_delta'],b['delta'],b['planned_duration'],float(go),float(not go),
            o['remaining'],goal-state[:2],o['beta'],o['force'],o['moment'],o['source']-o['measured_at']].astype('f')
    assert obs.shape==SCALE.shape and np.isfinite(obs).all() and obs[-1]>=-1.e-8
    return obs,np.array(b['delta'])
class EventPolicy(Policy):
    def draw(self,obs,stoch):
        mu=self.mean(obs)
        e=self.rng.standard_normal(4) if stoch else np.zeros(4)
        u=mu+self.std*e
        logp=(-.5*(e**2+np.log(2*np.pi))-np.log(self.std)-2*(np.log(2.)-u-np.logaddexp(0.,-2*u))).sum()
        return mu,u,np.tanh(u),float(logp)
def suggest(pi,o,j):
    obs,b=observe(o)
    t=ns()
    mu,z,raw,lp=pi.draw(obs,j.get('stochastic',False))
    latency=(ns()-t)/1e3
    if 'pulse' in j:raw=j['pulse']*np.array([1.,-1.,1.,-1.])*.25
    if not np.isfinite(np.r_[mu,z,raw,lp]).all() or np.max(abs(raw))>1:raise ValueError('nonfinite output')
    dirn=1 if o['phase']=='OUTBOUND' else -1
    da=.05*raw[:2];dv=.30*raw[2:]
    unbounded=np.abs(b)/SPAN+da
    alpha=np.clip(unbounded,0.,.2)
    act=dict(kind='expanded',alpha=alpha.tolist(),scale=(1+dv).tolist(),extra=0) if raw.any() else dict(kind='B')
    record=dict(observation=obs,mu=mu,latent=z,sampled_action=raw,logp=lp,nominal_step=b,
        delta_step_rad=dirn*SPAN*da,terminal_velocity_change_fraction=dv,alpha=alpha,
        alpha_clipped=abs(unbounded-alpha)>1.e-10,actor_us=latency)
    return act,record
