"""Small deterministic caches. No admission decision or sensor snapshot is stored."""
from functools import lru_cache
from fractions import Fraction as F

def install():
    import interval_certificate as ic
    import hermite_exact as h,original_exact_sampler as original
    from fast import ratval,deriv
    # Constructor keys include both endpoints, velocities/accelerations and duration.
    original.quintic=lru_cache(1024)(h.quintic)
    def evaluate(c,T,s,derivative=0):
        return ratval(deriv(tuple(c),derivative),F(s))/F(float(T))**derivative
    original.evaluate=evaluate
    # The scalar conversions in the frozen outward interval geometry are repeated.
    # Precision and type are explicit (Fraction and an equal float convert differently).
    make_I=ic.I
    @lru_cache(2048,typed=True)
    def cached_I(x,prec): return make_I(x)
    ic.I=lambda x:cached_I(x,ic.iv.prec)
    # Reuse interval results only for the identical two closed intervals and the
    # complete calibration used by geometry(). q includes all current-offset and
    # outward-rounding adjustments. The caller still checks its floor for every cell.
    from collections import OrderedDict
    from traction_mpc_stage5.geometry import STAGE5_GEOMETRY as st
    from numpy import asarray
    cache=OrderedDict();old=ic.geometry; sentinel=object()
    def geometry(q,env):
        g=env.geometry
        key=(ic.iv.prec,q[0]._mpi_,q[1]._mpi_,
             g.plane_x_world.tobytes(),g.plane_z_world.tobytes(),g.origin_world_m[2],
             tuple(g.hip_plane_m),g.thigh_length_m,g.cuff_distance_m,
             env.shank_length_upper_m,env.cuff_reference_translation_world_m[2],
             env.registered_proximal_installation_gap_lower_m,env.existing_shank_margin_m,
             st.cuff_bar_length_m,st.cuff_bar_radius_m,
             asarray(st.end_effector_from_cuff.rotation).tobytes(),
             asarray(st.end_effector_from_cuff.translation).tobytes(),
             ic.BED_HEIGHT_M,ic.SHANK_RADIUS_M,ic.THIGH_RADIUS_M,
             ic.SLEEVE_HALF_LENGTH_M,ic.SLEEVE_OUTER_RADIUS_M)
        v=cache.get(key,sentinel)
        if v is sentinel:
            v=old(q,env);cache[key]=v
            if len(cache)>4096:cache.popitem(last=False)
        else:cache.move_to_end(key)
        return v.copy()
    ic.geometry=geometry
