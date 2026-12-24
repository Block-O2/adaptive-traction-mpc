"""One-shot support feed-forward, with no identifier or plant dependency."""
from dataclasses import dataclass
import numpy as np
from support_c1 import from_load

@dataclass(frozen=True)
class Inherit:
    residual: np.ndarray
    duration: float = 0.75

    def __call__(self, state, acceleration, action, timestamp):
        # Keep fresh feedback and the normal filter. Release the load offset
        # at zero slope and curvature inside the statutory static interval.
        if timestamp>=self.duration:
            return action
        u=max(0.,timestamp/self.duration)
        return action + self.residual*(1.-u*u*u*(10.+u*(-15.+6.*u)))

def configure(prior,start,interface,arm):
    if arm=='split':
        return split_support(prior,start,interface)
    if arm=='anchor':
        model,calc=from_load(prior,start,interface,'support')
        calc.update(arm=arm,carry_nm=calc['unexplained'])
        return model,calc,Inherit(calc['unexplained'].copy())
    model,calc=from_load(prior,start,interface,arm)
    return model,calc,None

def split_support(prior,start,it):
    from registration import register
    from dataclasses import replace
    assert prior.sequence==0 and not prior.deployable_truth_consumed and prior.dynamics_sample_count==0
    assert not np.any(prior.state_residual_weights_nm)
    if not np.allclose(start,prior.rom_human.q_rest_rad,rtol=0,atol=1e-12):
        raise ValueError('SUPPORT_REST_ANCHOR')
    geo,fit=register(prior.geometry,start,it.human_position_world_m)
    tau=geo.generalized_input_from_wrench(start,it.measured_force_world_n,it.measured_moment_world_nm)
    c=np.cos([start[0],start[0]-start[1]])
    if min(abs(c))<.1:raise ValueError('SUPPORT_RANK')
    dual=np.array([tau.sum(),-tau[1]])/c
    shape=prior.beta[3:5]*fit['scales']
    basis=np.array([[c[0],c[1]],[0.,-c[1]]])
    base=basis@shape
    mu=float((tau@base)/(base@base))
    if not np.isfinite(np.r_[mu,dual]).all() or min(mu,*dual)<=0:
        raise ValueError('INVALID_STATIC_SUPPORT')
    # One pose cannot separate passive/preload bias and gravity. In the
    # remaining torque direction give the effective gravity 3:1 prior
    # variance vs unexplained offset, then release the offset locally.
    gravity=mu*shape+.75*(dual-mu*shape)
    b=prior.beta.copy()
    b[:2]*=mu*fit['reach']**2
    b[3:5]=gravity
    b[2]=geo.thigh_length_m*b[4]/prior.rom_human.gravity_m_s2
    floor=min(np.linalg.eigvalsh([[b[0]+2*u*b[2],-b[1]-u*b[2]],
                                   [-b[1]-u*b[2],b[1]]])[0]
              for u in (1.,np.cos(prior.rom_human.q_max_rad[1])))
    if floor<.03:raise ValueError('INERTIA_DOMAIN')
    model=replace(prior,geometry=geo,beta=b,sequence=1,geometry_source='ONLINE_ESTIMATED',
        dynamics_source='ONLINE_ESTIMATED',residual_source='FIXED_NOMINAL')
    remain=tau-basis@gravity
    fit.update(arm='split',tau=tau,standard=base,loading=mu,dual=dual,gravity=gravity,
        unexplained=tau-mu*base,carry_nm=remain,min_eigen=floor,source_s=it.sample_timestamp_s,
        wrench=np.r_[it.measured_force_world_n,it.measured_moment_world_nm],
        measured_position=it.human_position_world_m,measured_rotation=it.human_rotation_world)
    return model,fit,Inherit(remain.copy())

def balance_feedback(carry,geo,start,y,it,feedback):
    # The loaded robot target already contributes some effort. Subtract
    # its generalized component once, in the same frame as measured support.
    force=feedback.force_total_n
    moment=feedback.moment_total_nm+np.cross(y.attachment_position_m-it.human_position_world_m,force)
    servo=geo.generalized_input_from_wrench(start,force,moment)
    result=Inherit(carry.residual-servo)
    return result,dict(unallocated=carry.residual,servo=servo,initial=result.residual,duration=result.duration)
