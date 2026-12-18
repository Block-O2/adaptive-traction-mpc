"""P5 finite constant-jerk action domain and reference samples."""
import numpy as np
from period44 import H

def feasible_range(q,v,a,V,A,rom):
    # z=j*H/A. Exact semi-infinite velocity bounds reduce to endpoints
    # and a stationary point of 2H*(bound-v-a*t)/(A*t*t).
    lo=(-A-a)/A
    hi=(A-a)/A
    for bound,lower in [(0*v,True),(V,False)]:
        with np.errstate(invalid='ignore',divide='ignore'):
            critical=2*(bound-v)/a
        times=np.array([H+0*v,np.where((critical>0)&(critical<H),critical,H)])
        z=2*H*(bound-v-a*times)/(A*times**2)
        if lower:lo=np.maximum(lo,z.max(axis=0))
        else:hi=np.minimum(hi,z.min(axis=0))
    base=q+v*H+a*H**2/2
    lo=np.maximum(lo,6*(rom[:,0]-base)/(A*H**2))
    hi=np.minimum(hi,6*(rom[:,1]-base)/(A*H**2))
    return lo,hi

def jets(x,j,t):
    t=np.array(t)[None,:,None];j=j[:,None,:]
    return (x.q_rad+x.dq_rad_s*t+x.ddq_rad_s2*t**2/2+j*t**3/6,
            x.dq_rad_s+x.ddq_rad_s2*t+j*t**2/2,x.ddq_rad_s2+j*t)


def measured_residual(model, observation, interface, acceleration):
    from wrench_proxy import model_wrench
    state = observation.as_array()
    measured = np.r_[interface.measured_force_world_n, interface.measured_moment_world_nm]
    return measured - model_wrench(model, state[:2], state[2:], acceleration), observation.sample_timestamp_s
