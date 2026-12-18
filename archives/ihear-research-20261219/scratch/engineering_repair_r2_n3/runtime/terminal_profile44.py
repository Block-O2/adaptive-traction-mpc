"""Profile the exact terminal request that exhausted its Scientific allowance."""
import os,sys,json,pickle,cProfile,pstats
from pathlib import Path
root=Path(__file__).resolve().parent
d=Path(os.environ['P43_DATA'])
sys.path.insert(0,str(root/'controller'))
from baseline import np
import optimize,geometry41,geometry_fast44,light_packet,side_native,fast42
from exact_cache import install
from original_exact_sampler import install as sampler
from light_policy import LocalPolicy,Waypoint
tag=sys.argv[1]
rows=json.loads((d/'runs'/tag/'plans.json').read_text())
inputs=[pickle.loads(v) for v in pickle.loads((d/'measurements'/tag/'inputs.pkl').read_bytes())]
optimize.install()
light_packet.geometry=geometry41.geometry
side_native.install(False)
os.environ['PILOT41_V2']='1'
fast42.install()
geometry_fast44.install()
install()
sampler()
prev=rows[-2]
assert prev['mode']=='TERMINAL_CAPTURE'
i=max(i for i,r in enumerate(rows) if r.get('mode')=='TERMINAL_CAPTURE' and r['index']==1)
kw=inputs[-1]
p=LocalPolicy('C3')
p.phase=prev['phase']
p.best,p.mark,p.since=prev['best'],prev['mark'],prev['mark_time']
p.latch=True
p.route_goal=np.asarray(prev['waypoint'])
p.trigger='terminal'
p.route_finishes=True
p.route=Waypoint(inputs[i]['x'],p.route_goal,kw['limits'],kw['phase'].sign)
p.index=prev['index']
p.endpoint(kw,kw['x'])
import time
measure=[]
for _ in range(4):
    p.index=prev['index']
    t=time.monotonic_ns()
    result=p(**kw)
    measure.append((time.monotonic_ns()-t)/1e6)
p.index=prev['index']
with cProfile.Profile() as prof:p(**kw)
with (d/('profile_'+tag+('_split' if os.getenv('P44_SPLIT_FIRST') else '')+'.txt')).open('w') as f:
    print(measure,file=f)
    pstats.Stats(prof,stream=f).strip_dirs().sort_stats('cumtime').print_stats(45)
