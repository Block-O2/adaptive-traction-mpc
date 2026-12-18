"""Use the frozen 3C.6 service and identical probes. Generate only the small harness diff."""
from rest7 import *
from calc7 import apply_arm,hits
import inspect,difflib,gc,textwrap,grid6,service6,equal6
from pathlib import Path
class Fixed(Process):
    def __init__(self,name):
        # Let the unmodified fork see only the designated worker CPU.
        pair=list(map(int,os.environ['CPU_PAIR'].split(',')))
        os.sched_setaffinity(0,{pair[1]})
        try:super().__init__(name)
        finally:os.sched_setaffinity(0,set(pair))
        assert self.env['worker_cpu']==pair[1]
class Deep7(equal6.Deep):
    def after(self,k,arm,g,e):
        return super().after(k,0 if arm==5 else 5,g,e)
def harness():
    old=inspect.getsource(service6.run)
    s=old
    def sub(a,b):
        nonlocal s
        assert s.count(a)==1,a
        s=s.replace(a,b)
    sub('for k,m in enumerate(F[:limit]):','for k in range(limit):')
    sub('m=F[N];o,it=', 'if pace:study.rest_until(up.epoch+N*H)\n                m=F[N];o,it=')
    sub('j,waiting,recv=up.poll(k,pace)','j,waiting,recv=up.poll(k,pace)\n            m=F[k]')
    sub('if hook:hook.finish(path)','up.finish_log()\n        if hook:hook.finish(path)')
    sub('closed=up.closed,','closed=up.closed,fusion=list(hits),')
    Path('results/service.diff').write_text(''.join(difflib.unified_diff(old.splitlines(True),s.splitlines(True),
          fromfile='3C.6/service6.run',tofile='3C.7/run')))
    scope=dict(vars(service6),Upper=Pipeline,Process=Fixed,timers=times,enable=apply_arm,hits=hits)
    exec(compile(s,'<3C.7-run>','exec'),scope)
    return scope['run']
def trial(tag):
    logic=tag.startswith('logic')
    pair=tag.startswith('pair') or logic
    code=int(tag[-1])
    Pipeline.remote=code in (1,3)
    Pipeline.check=logic
    channel.solve=dispatch if Pipeline.remote else solve_motion
    arms=[5,7] if pair else [7 if code>=2 else 5]
    # Identical warmed service, new process for each trial. Baseline wake order is retained.
    events=[]
    def record(phase,info):events.append((now(),phase,info['generation']))
    fn=harness()
    gc.callbacks.append(record)
    try:
        fn(tag,arms,N,35107+ord(tag[-2]),hook=Deep7() if logic else None,pace=not pair,warm=1)
    finally:
        gc.callbacks.remove(record)
        save(Path('raw')/tag/'gc.json',events)
    print(tag,'fusion',hits)
if __name__=='__main__':trial(sys.argv[1])
