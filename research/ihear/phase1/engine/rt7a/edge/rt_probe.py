"""Additional diagnostic only. All elapsed units ns, inclusive scopes."""
import os,time
import controller,entry_c1,task,cd_switch,cd_assets,common,task_cpp_bridge,admission
from collections import defaultdict
assert os.environ['RT_SIM']=='diagnostic'
times=defaultdict(list)
def watch(obj,attr,key=None):
    fn=getattr(obj,attr)
    def call(*args,**kw):
        a=time.monotonic_ns();b=time.thread_time_ns()
        try:return fn(*args,**kw)
        finally:
            times[(key or attr) if attr!='store' else args[0]].append((a,time.monotonic_ns()-a,time.thread_time_ns()-b))
    setattr(obj,attr,call)
for m,names in [(entry_c1,'store stationary session sample verify_support'),(task.Task,'take write trace frame_observer read_clock _session_frame pull admit _lean_finish_motion'),
 (task_cpp_bridge.Live,'propose consume'),(cd_switch.Exchange,'poll submit before_dispatch commit'),(cd_switch,'check preview install belief prepare snapshot'),
 (task,'store'),(task_cpp_bridge,'carry')]:
    for name in names.split():watch(m,name)
watch(common.InterfaceAwareHumanStateObserver,'update','observer_direct')
for fn in ('capture','sample','step','update','advance','observe'):
    if hasattr(common.CausalMeasurementLayer,fn) and callable(getattr(common.CausalMeasurementLayer,fn)):
        watch(common.CausalMeasurementLayer,fn,'sensor_'+fn)
try:controller.simulate()
finally:common.store('probe.json',times)
