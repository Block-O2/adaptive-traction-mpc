"""Single B1 worker, original CPU affinity and fixed A5 selection."""
import os
from upper import Process
from final6 import switch,le
base_prepare=le.prepare_executable_command_context

def apply_arm(i):
    assert i in (0,5)
    switch(i)
    le.prepare_executable_command_context=base_prepare

class Fixed(Process):
    def __init__(self,name):
        # Let the unmodified fork see only the designated worker CPU.
        pair=list(map(int,os.environ['CPU_PAIR'].split(',')))
        os.sched_setaffinity(0,{pair[1]})
        try:super().__init__(name)
        finally:os.sched_setaffinity(0,set(pair))
        assert self.env['worker_cpu']==pair[1]

def index_fresh(w):
    # Private append-only session. CaptureLog.capture enforces strictly increasing
    # physical times before every append. An old or near-equal lookup still uses
    # the original reverse scan, error tolerance and recorded stamp.
    original=w.source_ns
    def source_ns(t):
        a=w.samples
        if a and float(t)-a[-1]['sample_time_s']>1e-12:
            return w.clock()
        return original(t)
    w.source_ns=source_ns
