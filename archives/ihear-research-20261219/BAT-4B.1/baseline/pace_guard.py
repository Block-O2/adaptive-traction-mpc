"""Same slot and causal release. Short final waits only. No process ownership changes."""
from joined_pass import *
import gc,time,resource
@contextmanager
def measure_gc(defer):
    events=[];start={};active=gc.isenabled()
    def record(event,info):
        t=now();g=info['generation']
        if event=='start':start[g]=(t,cpu())
        elif g in start:
            a,b=start.pop(g)
            events.append(dict(start_ns=a,end_ns=t,gen=g,wall_ns=t-a,cpu_ns=cpu()-b,collected=info['collected']))
    m=lambda:resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    memory=m();gc.collect()
    gc.callbacks.append(record)
    if defer and active:gc.disable()
    try:yield
    finally:
        gc.callbacks.remove(record)
        if active and not gc.isenabled():gc.enable()
        table('collector.csv',events)
        store('collector.json',dict(initial=active,defer=defer,collections=len(events),max_us=max([r['wall_ns']*.001 for r in events] or [0]),
              peak_before_kib=memory,peak_end_kib=m(),thread=cpu(),during_pause='current bounded trial process only'))
@contextmanager
def wait_at_writer():
    base=span.generate
    def gen():
        src=base()
        port=(out/'native_port.cpp').read_text(encoding='utf-8-sig')
        # The 19th old step is normally complete within one h of our
        # permissible write window. Don't request a sub-250 us sleep here.
        port=once(port,'if(x->deadline)wait_release(x->deadline-250000+1);','''if(x->deadline) {
        const Int earliest=x->deadline-250000+1;
        if (earliest-x->ready>250000)wait_release(earliest);
        else while(nanosec()<earliest)std::atomic_signal_fence(std::memory_order_seq_cst);
    }''')
        return once(src,'#include "native_port.cpp"',port)
    with patch.object(span,'generate',gen):yield
@contextmanager
def session_options():
    with ExitStack() as s:
        if 'unchanged_wait' not in sys.argv:s.enter_context(wait_at_writer())
        s.enter_context(measure_gc('normal_gc' not in sys.argv))
        yield
def paced(cls=LeanEntry,front=SinglePass,exposed=SingleLoadPass,prepare=identity_setup):
    with session_options():once_integrated(cls,front,exposed,prepare)
if __name__=='__main__':paced()
