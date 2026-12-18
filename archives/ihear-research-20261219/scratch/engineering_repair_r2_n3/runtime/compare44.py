"""Replay both policies from the identical pre-decision state for each snapshot."""
from pathlib import Path
import copy,json,os,pickle,sys,time
from fractions import Fraction
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root/'controller'))
from baseline import np
import optimize,geometry41,light_packet,side_native,fast42
import geometry_fast44 as geometry44
from light_policy import LocalPolicy
import isolated_worker as worker
from exact_cache import install
from original_exact_sampler import install as sampler
from native_integration import model_key
from period44 import PERIOD_MS,H,FEEDBACK_TICKS
import reference43 as ref

data=Path(os.environ['P43_DATA'])
tag=sys.argv[1]
out=data/(tag+'.json')
if out.exists():raise FileExistsError(out)
source=(root.parent/'single_layer_force_mpc_v01_pilot4_1/measurements/sci_v2/inputs.pkl' if PERIOD_MS==40
        else data/'measurements/sci_reference/inputs.pkl')
inputs=pickle.loads(source.read_bytes())
optimize.install()
light_packet.geometry=geometry41.geometry
raw_box=light_packet.qbox
side_native.install(False)
os.environ['PILOT41_V2']='1'
fast42.install()
install()
sampler()
stats=geometry44.install()
pol=LocalPolicy('C3')
rows=[]
geom=dict(subboxes=0,different=0,grid_points=0,max_jet=0.,bad_entries=0)
def run(p,kw,mode):
    os.environ['P44_SEARCH']=mode
    worker.policy=p
    belief=kw['belief']
    key=model_key(belief,kw['scheduler'].clearance_evaluator)
    args=dict(kw)
    del args['belief']
    args['belief_bytes']=pickle.dumps(belief,protocol=5)
    blob=pickle.dumps(args,protocol=5)
    start=time.monotonic_ns()
    budget=35_000_000
    payload,error,begin,end=ref.solve('MPC',0,blob,key,start+(budget if mode=='anytime' else 2_000_000_000),False)
    result=dict(error=error,ms=(end-start)/1e6,deliver35=bool(payload and end<=start+budget))
    if payload:
        packet,row=pickle.loads(payload)
        result.update({k:row.get(k) for k in ('mode','cost','pred','rj','progress','selected','first_cert_ms','refinement')})
        result['digest']=packet.normal.digest
        if mode=='full':
            # Every dyadic eighth of every actually selected normal and default
            # stop piece. The independent power-basis implementation is frozen.
            for sched,g in ((packet.normal,packet.normal_grid),(packet.stops[-1],packet.brake_grid)):
                for piece in sched.plan.pieces:
                    for j in range(8):
                        a,b=Fraction(j,8),Fraction(j+1,8)
                        geom['subboxes']+=1
                        geom['different']+=int(not np.array_equal(raw_box(piece,a,b),light_packet.qbox(piece,a,b)))
                for i in (0,g.count//2,g.count):
                    geom['grid_points']+=1
                    geom['max_jet']=max(geom['max_jet'],max(abs(ref.jet(sched.sample(min(i*.00025,sched.duration_s)))-ref.jet(g.at(i)))))
    return result
try:
    for i,raw in enumerate(inputs):
        kw=pickle.loads(raw)
        state={k:copy.deepcopy(v) for k,v in vars(pol).items() if k!='record'}
        twin=LocalPolicy('C3')
        vars(twin).update(state)
        if i%2==0:
            full=run(pol,kw,'full')
            limited=run(twin,kw,'anytime')
        else:
            limited=run(twin,kw,'anytime')
            full=run(pol,kw,'full')
        rows.append(dict(i=i,phase=kw['task_phase'].value,full=full,limited=limited))
finally:
    out.write_text(json.dumps(dict(period_ms=PERIOD_MS,feedback_ticks=FEEDBACK_TICKS,
        entry_ms=list(range(0,PERIOD_MS+1,5)),mechanics_samples=21,rows=rows,geometry=geom,
        geometry_counts=stats,source=str(source)),indent=1))
