"""Reuse pure measured mechanics within one native command construction."""
import pickle
from contextvars import ContextVar
from functools import wraps
import numpy as np
scope=ContextVar('native_control_scope',default=None)
hits=[0,0]
def scoped(fn):
    @wraps(fn)
    def call(*a,**kw):
        binding=scope.set({})
        try:return fn(*a,**kw)
        finally:scope.reset(binding)
    return call

def install():
    import sys
    from traction_mpc_stage5 import loaded_execution as le
    from loaded_context_reuse import aliases
    import native_moving_transaction as mt
    original=le.build_stage5_loaded_execution_context
    def build(**kw):
        cache=scope.get()
        if cache is None:return original(**kw)
        # One synchronous invocation, same measured inputs and no new control or
        # estimator update. Equal target values may have distinct wrapper objects.
        key=(tuple(id(kw[k]) for k in ('plant','measurement','observation','interface_state','human_model','cuff_allocator')),
             float(kw['plant'].data.time),pickle.dumps(kw['target'],protocol=5))
        if key in cache:
            hits[0]+=1
            return cache[key]
        hits[1]+=1
        value=original(**kw)
        cache[key]=value
        return value
    aliases(original,build)
    # execute_adapter owns a private globals dictionary, outside module aliases.
    mt.execute_interval.__globals__['build_stage5_loaded_execution_context']=build
    aliases(mt.execute_interval,scoped(mt.execute_interval))
    from light_packet import LocalSchedule
    sample=LocalSchedule.sample
    def sampled(self,t):
        buf=getattr(self,'_jet_cache',None)
        if buf is None:
            buf={}
            self._jet_cache=buf
        if t not in buf:
            if len(buf)>=64:buf.clear()
            buf[t]=sample(self,t)
        v=buf[t]
        return type(v)(v.q_rad.copy(),v.dq_rad_s.copy(),v.ddq_rad_s2.copy())
    LocalSchedule.sample=sampled
