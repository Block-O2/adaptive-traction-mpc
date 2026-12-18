from pathlib import Path
import json,os,sys,pickle,time
from types import SimpleNamespace
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root/'controller'))
from baseline import np
import side_native
side_native.install(True)
import native_geometry,owner44
native_geometry.install()
d=Path(os.environ['P43_DATA'])
kw=pickle.loads(pickle.loads((d/'measurements/sci_reference/inputs.pkl').read_bytes())[0])
clear=kw['scheduler'].clearance_evaluator
qs=np.load(d/'B/host_repair09/dense.npy')[::73,7:9]
data=[clear.evaluate(q) for q in qs]
wall=SimpleNamespace(sampled_estimates=[{'sample_time_s':0.}])
owner44.install(dict(qualification_arm='commissioning_only',clearance=clear,runtime={'wall_session':wall}))
maximum=0.
for i,(q,val) in enumerate(zip(qs,data)):
    wall.sampled_estimates[-1]['sample_time_s']=i*.005
    for _ in range(2):maximum=max(maximum,abs(val-clear.evaluate(q)))
assert maximum==0
(d/'cache_regression44.json').write_text(json.dumps(dict(states=len(qs),evaluations=2*len(qs),maximum_error_m=maximum)))
