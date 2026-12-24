"""Exclusive elapsed times on each thread. Worker and owner timelines stay separate."""
from collections import defaultdict
from contextlib import contextmanager
from threading import local,current_thread
from time import perf_counter_ns
from functools import wraps
import numpy as np
data=defaultdict(list);state=local()
@contextmanager
def meter(name):
    stack=getattr(state,'stack',None)
    if stack is None:stack=[];state.stack=stack
    start=perf_counter_ns();frame=[0];stack.append(frame)
    try:yield
    finally:
        elapsed=perf_counter_ns()-start;stack.pop()
        if stack:stack[-1][0]+=elapsed
        data[(current_thread().name,name)].append((elapsed-frame[0])*1e-6)
def wrapped(fn,name):
    @wraps(fn)
    def call(*args,**kw):
        with meter(name):return fn(*args,**kw)
    return call
def report():
    return {t+'/'+k:{'calls':len(a),'sum_ms':sum(a),'p':np.percentile(a,[50,95,99,100]).tolist()} for (t,k),a in data.items()}
def install(runtime):
    from traction_mpc_stage5 import human_waypoint_shadow as hw
    from traction_mpc_stage5 import loaded_execution as le
    from traction_mpc_stage4 import safety_filter as sf
    observer_type=type(runtime['observer']);observer_type.update=wrapped(observer_type.update,'observer')
    for obj,name,key in [(runtime['contract'],'command','tracking_feedback'),(runtime['contract'],'prepare','loaded_target'),(runtime['supervisor'],'command','supervisor'),(runtime['plant'],'apply_executable_command','torque_writer'),(runtime['plant'],'step_native','physics'),(hw,'filter_stage5_executable_action_with_pose','safety_filter'),(sf,'_nominal_wrenches','allocator'),(runtime['wall_session'],'prepare_apply','prepare_write'),(runtime['wall_session'],'next_control_tick','native_interval'),(runtime['plan_lifecycle'],'records','request_accounting'),(runtime['monitor'],'update','split_monitor'),(runtime['authority'],'evaluate','authority')]:
        setattr(obj,name,wrapped(getattr(obj,name),key))
