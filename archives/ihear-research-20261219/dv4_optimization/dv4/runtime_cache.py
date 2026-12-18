"""Second iteration. Cache physical-independent arithmetic only, never lifecycle/admission."""
from collections import OrderedDict,Counter
from functools import lru_cache
import pickle
import numpy as np
stats=Counter()

def install():
    from fractions import Fraction
    import original_exact_sampler as oes,inspect,ast,textwrap
    from native_integration import PolynomialSchedule
    from exact_runtime_reference import ExactSchedule
    from traction_mpc_stage5 import human_waypoint_scheduler as native
    from traction_mpc_stage5.architecture_recovery_v2.phase3_human_waypoint import AdaptiveMechanicsScreenV22 as Screen
    def data(a):
        x=np.asarray(a);return x.dtype.str,x.shape,x.tobytes()
    def unpack(z):
        dtype,shape,raw=z;return np.frombuffer(raw,dtype=dtype).reshape(shape)
    # Same coefficient reconstruction and check at every query. Cache determinant inputs only.
    original_coeff=native._quintic_coefficients
    @lru_cache(2048)
    def coefficients(q0,v0,q1,v1,h):
        return original_coeff(unpack(q0),unpack(v0),unpack(q1),unpack(v1),h)
    def coeff(q0,v0,q1,v1,h):
        return coefficients(data(q0),data(v0),data(q1),data(v1),h)
    src=inspect.getsource(oes.install)
    target='native._quintic_coefficients(';assert src.count(target)==1
    ns={**oes.__dict__,'_memo_coeff':coeff}
    exec(compile(src.replace(target,'_memo_coeff('),'<isolated sampler>', 'exec'),ns)
    oes.install=ns['install']
    # Each plan and its phase are frozen; Phase stores read-only coordinate vectors.
    # Return private arrays just as a newly evaluated sample would.
    for cls in (PolynomialSchedule,ExactSchedule):
        orig=cls.sample
        def sample(self,t,_fn=orig):
            memo=self.__dict__.setdefault('_dv4_samples',{})
            key=float(t)
            if key in memo:
                stats['sample_hit']+=1
                typ,vals=memo[key]
                return typ(*(v.copy() for v in vals))
            x=_fn(self,t)
            if len(memo)>=160:memo.clear()
            memo[key]=type(x),tuple(v.copy() for v in (x.q_rad,x.dq_rad_s,x.ddq_rad_s2))
            stats['sample_miss']+=1
            return x
        cls.sample=sample
    # Original mechanics screen only consumes the frozen belief, sample values,
    # grid/count, limits and candidate label. No measured offset or plant state
    # enters it. Geometry at the latest offset is always checked separately.
    old_screen=Screen.evaluate
    store=OrderedDict()
    def screen(self,belief,candidate,schedule):
        if type(schedule) in (PolynomialSchedule,ExactSchedule):
            ident=(type(schedule),schedule.plan, data(schedule.coordinates.start),
                   data(schedule.coordinates.goal))
        elif type(schedule) is native.QuinticHumanWaypointSchedule:
            ident=(type(schedule),pickle.dumps(schedule,protocol=5))
        else:return old_screen(self,belief,candidate,schedule)
        key=(self,ident,pickle.dumps(belief,protocol=5),candidate.label)
        if key in store:
            stats['mechanics_hit']+=1;store.move_to_end(key);return store[key].copy()
        r=old_screen(self,belief,candidate,schedule);stats['mechanics_miss']+=1
        store[key]=r.copy()
        if len(store)>2048:store.popitem(last=False)
        return r
    Screen.evaluate=screen
