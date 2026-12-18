"""Same captured jobs with the first certified grid action, no time cutoff."""
from pathlib import Path
import os,sys,json,time,pickle
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root/'controller'))
from baseline import np
import optimize,geometry41,light_packet,side_native,fast42,geometry_fast44
from native_integration import model_key
import reference43 as ref
from exact_cache import install
from original_exact_sampler import install as sampler
from light_policy import LocalPolicy
d=Path(os.environ['P43_DATA'])
optimize.install()
light_packet.geometry=geometry41.geometry
side_native.install(False)
os.environ['PILOT41_V2']='1'
fast42.install()
geometry_fast44.install()
install()
sampler()
os.environ.update(P44_SEARCH='anytime',P44_OWNER='1',P44_REUSE='1',P44_GRID_ONLY='1')
out={}
for folder in sorted((d/'measurements').glob('host_*')):
    if not (folder/'requests44.pkl').exists():continue
    req=[r for r in json.loads((folder/'provider.json').read_text()) if r['event']=='request']
    blobs=pickle.loads((folder/'requests44.pkl').read_bytes())
    trials=[]
    for trial in range(3):
        ref.worker.policy=LocalPolicy('C3')
        ref.checkpoint=None
        for job,blob in zip(req,blobs,strict=True):
            kw=pickle.loads(blob)
            belief=pickle.loads(kw['belief_bytes'])
            key=(belief.sequence,__import__('hashlib').sha256(kw['belief_bytes']).hexdigest(),model_key(belief,kw['scheduler'].clearance_evaluator)[2])
            payload,err,begin,end=ref.solve('MPC',job['index'],blob,key,time.monotonic_ns()+2_000_000_000,False)
            avail=(job['deadline_ns']-job['worker_start'])/1e6
            trials.append(dict(id=job['id'],trial=trial,actual_error=job.get('error'),replay_error=err,
                replay_first_deliverable_ms=(end-begin)/1e6,actual_available_ms=avail,over_ms=(end-begin)/1e6-avail))
    out[folder.name]=trials
(d/'shortfall44_final.json').write_text(json.dumps(out,indent=1))
