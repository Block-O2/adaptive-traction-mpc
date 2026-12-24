"""Scratch-only runtime substitutions. Each process serves one fixed physical plant."""
from fractions import Fraction as F
from functools import lru_cache
from time import monotonic_ns, thread_time_ns
import numpy as np
import mujoco

def install():
    from traction_mpc_stage5.full3d_adaptive_integration_v1.fast_plant import CachedStage5CR12SensorBoundaryPlant as Plant
    from traction_mpc_stage5.full3d_adaptive_integration_v1.wall_physics import WallPhysicsSession
    from traction_mpc_stage5.full3d_adaptive_integration_v1.fast_interface import parameter_key
    import light_packet as packet
    import light_policy
    from profiling import data
    from threading import current_thread
    WallPhysicsSession.scientific = False
    original_soft = Plant._apply_soft_limit
    def soft(plant):
        human = plant.human
        key = (tuple(human.q_min_rad),tuple(human.q_max_rad),human.soft_limit_margin_rad,human.soft_limit_numerical_tolerance_rad)
        if getattr(plant,"_limits_key",None) != key:
            plant._inside_low = np.asarray(key[0])+key[2]-key[3]
            plant._inside_high = np.asarray(key[1])-key[2]+key[3]
            plant._limits_key = key
        i,j=plant.human_qpos_indices
        q=plant.data.qpos
        if plant._inside_low[0]<=q[i]<=plant._inside_high[0] and plant._inside_low[1]<=q[j]<=plant._inside_high[1]:
            plant.data.qfrc_applied.fill(0.)
        else:
            original_soft(plant)
    Plant._apply_soft_limit = soft
    def refresh(plant):
        m,d=plant.model,plant.data
        d.eq_active[plant.weld_id]=0
        mujoco.mj_fwdPosition(m,d)
        mujoco.mj_fwdVelocity(m,d)
        plant._apply_soft_limit()
        plant._apply_interface()
        # Position and velocity stages have just run on this same state.
        if m.nsensor or m.nplugin or m.opt.enableflags:
            mujoco.mj_forward(m,d)
        else:
            mujoco.mj_forwardSkip(m,d,mujoco.mjtStage.mjSTAGE_VEL,0)
    Plant._refresh=refresh

def instrument_requests():
    import light_policy
    from profiling import data
    from threading import current_thread
    decide=light_policy.LocalPolicy.decide
    def timed(policy,**kw):
        thread=current_thread().name
        start={k:len(v) for k,v in data.items() if k[0]==thread}
        n=len(policy.record)
        tic=monotonic_ns()
        cpu=thread_time_ns()
        try:
            return decide(policy,**kw)
        finally:
            elapsed=(monotonic_ns()-tic)/1e6
            core=(thread_time_ns()-cpu)/1e6
            if len(policy.record)>n:
                policy.record[-1].update(worker_ms=elapsed,thread_cpu_ms=core,
                    source=kw["source"],model=kw["belief"].sequence,offset=kw["offset"].tolist(),
                    buckets_ms={k[1]:sum(v[start.get(k,0):]) for k,v in data.items() if k[0]==thread and len(v)>start.get(k,0)})
    light_policy.LocalPolicy.decide=timed
