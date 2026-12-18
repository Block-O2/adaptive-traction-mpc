"""Necessary state-dependent shank clearance for a directed normal reference."""
from math import atan2, cos, hypot, pi, sin, sqrt
import numpy as np

from fractions import Fraction as F
from functools import lru_cache
from normal_reference import fork_values
from period44 import DT, H
from terminal_room import AxisRoom

NODES = np.linspace(0., H, round(H/DT)+1)


def shank_curvature(envelope, velocity, acceleration):
    vh, vk = velocity
    ah, ak = acceleration
    return (envelope.geometry.thigh_length_m*(ah+vh**2)
            + envelope.shank_length_upper_m*(ah+ak+(vh+vk)**2))


@lru_cache(maxsize=128)
def reachable_axis(q, v, a, A, V, rom, sign, goal, tol, held):
    # Grid pairs frequently share one axis. Cache only immutable inputs and
    # scalar interval endpoints, including phase, goal and arrival semantics.
    room = AxisRoom(q,v,a,goal,A,sign,tol,0.,0.,V,rom,held)
    interval = room.released_bounds()
    # Future measured arrival is unknown. Include the possible stationary
    # branch, even for a rest position just beyond the goal center.
    if held is None and v==a==0 and abs(q-F(goal))<=F(tol) and rom[0]<=q<=rom[1]:
        interval = (min(interval[0],0),max(interval[1],0)) if interval else (0,0)
    if interval is None:
        return None
    return tuple(sorted(float(sign*y) for y in interval))


def reachable_box(sample, limits, rom, sign, goal, tol, held):
    """Outer endpoints of the same R1.2 interval, intersected with release."""
    bounds = []
    for i,(q,v,a) in enumerate(zip(*fork_values(sample))):
        interval = reachable_axis(q,v,a,limits.acceleration[i],limits.velocity[i],
                                  tuple(rom[i]),int(sign[i]),goal[i],tol[i],
                                  None if held is None else bool(held[i]))
        if interval is None:
            return None
        bounds.append(interval)
    return np.array(bounds)



def recovery_time(rate, acceleration, jerk, final_acceleration):
    """Last minimum of the tangent-plane clearance under the optimistic ramp."""
    rate_h = rate + H*(acceleration + .5*H*jerk)
    if rate_h < 0:
        return H - rate_h/final_acceleration
    if jerk > 0:
        disc = acceleration**2 - 2*jerk*rate
        if disc >= 0:
            # Last root (negative to positive). Rationalize if subtracting
            # two similar positive numbers.
            d = sqrt(disc)
            t = -2*rate/(acceleration+d) if acceleration > 0 else (d-acceleration)/jerk
            if 0 < t <= H:
                return t
    elif acceleration > 0 and rate < 0:
        if jerk == 0:
            return min(H, -rate/acceleration)
        disc = acceleration**2 - 2*jerk*rate
        if disc>=0:
            t = -2*rate/(acceleration+sqrt(disc))
            if 0<t<=H:
                return t
    return 0.


def shank_state(sample, envelope, limits, rom, sign, goal, tol, held=None):
    q,v,a=sample.q_rad,sample.dq_rad_s,sample.ddq_rad_s2
    geom=envelope.geometry
    L,S=geom.thigh_length_m,envelope.shank_length_upper_m
    px,pz=geom.plane_x_world[2],geom.plane_z_world[2]
    radius=hypot(px,pz)
    tilt=atan2(px,pz)
    hip=q[0]+tilt
    phi=hip-q[1]
    diff_v=v[0]-v[1]
    diff_a=a[0]-a[1]
    distal=sin(phi)<0
    # At the min(knee,ankle) kink report the forward directional jet.
    if sin(phi)==0:
        ds=cos(phi)*diff_v
        distal=ds<0 or (ds==0 and cos(phi)*diff_a<0)
    length=S if distal else 0.
    gradient=radius*np.array([L*cos(hip)+length*cos(phi),-length*cos(phi)])
    rate=float(gradient@v)
    tangent_acc=float(gradient@a)
    ddg=tangent_acc-radius*(L*sin(hip)*v[0]**2+length*sin(phi)*diff_v**2)
    g0=float(envelope.margins(q)['distal_shank_m'][0])
    rec=dict(g_m=g0,g_dot_m_s=rate,g_ddot_m_s2=ddg,D_g_m=0.,margin_m=g0,
             branch='ankle' if distal else 'knee',time_s=0.)
    if not distal or abs(hip)>=pi/2 or abs(phi)>=pi/2:
        return dict(rec,method='outside_local_branch')
    box = reachable_box(sample, limits, rom, sign, goal, tol, held)
    if box is None:
        return dict(rec,method='empty_directed_domain')
    # Select one componentwise extremum. An outer bisection endpoint and
    # the independent tail acceleration need not form an attainable motion.
    b = np.array([box[0,1],box[1,0]])
    tail_b = np.array([limits.acceleration[0],-limits.acceleration[1]])
    j = (b-a)/H
    t = recovery_time(rate,tangent_acc,float(gradient@j),float(gradient@tail_b))
    rec.update(time_s=t,b_rad_s2=box.tolist(),corner_b=b.tolist(),
               jerk_rad_s3=((box-a[:,None])/H).tolist())
    def monotone(duration):
        extent = sign*limits.velocity*duration
        lo = np.maximum(rom[:,0],q+np.minimum(0.,extent))
        hi = np.minimum(rom[:,1],q+np.maximum(0.,extent))
        angles = np.array([lo[0],hi[0],lo[0]-hi[1],hi[0]-lo[1]])+tilt
        return max(abs(angles))<pi/2
    if not monotone(H):
        return dict(rec,method='outside_monotone_box')
    # For t>H only, relax to the global acceleration bound after this
    # constrained first segment. All position kernels are nonnegative.
    check_t = t if t and monotone(t) else 0.
    times = np.append(NODES,check_t)[:,None]
    u = np.minimum(times,H)
    tail = times-u
    poses = q+u*(v+u*(a/2+u*j/6))+tail*(v+u*(a+u*j/2)+tail*tail_b/2)
    move = times*sign*limits.velocity
    poses = np.clip(poses,np.maximum(rom[:,0],q+np.minimum(0.,move)),
                    np.minimum(rom[:,1],q+np.maximum(0.,move)))
    gaps = envelope.margins(poses)['distal_shank_m']
    node = int(np.argmin(gaps[:-1]))
    deduction = shank_curvature(envelope,limits.velocity,limits.acceleration)*DT**2/8
    node_cap = float(gaps[node]-deduction)
    point_cap = float(gaps[-1])
    margin = min(g0,point_cap,node_cap)
    return dict(rec,method='directed_state_bound',D_g_m=g0-margin,margin_m=margin,
                event_checked_s=check_t,point_cap_m=point_cap,node_index=node,
                node_sample_upper_m=float(gaps[node]),node_cap_m=node_cap,
                deduction_m=float(deduction),limiting_test=(
                    'NODE_CERTIFICATE' if node_cap<=point_cap else 'CONTINUOUS_LOSS'))
