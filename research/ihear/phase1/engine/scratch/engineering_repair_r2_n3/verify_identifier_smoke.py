"""Count and prohibit commissioning or TASK identifier calls in the Scientific smoke."""
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
import json
import os
import runpy
import sys
from unittest.mock import patch

root=Path(__file__).resolve().parent
runtime=root/'runtime'
sys.path[:0]=[str(runtime/'controller'),str(runtime)]
import baseline
rt=baseline.rt
tag=sys.argv[1]
destination=Path(os.environ['P43_DATA'])/'measurements'/tag/'identifier_calls.json'
counts=Counter()
def blocked(name):
    def reject(*args,**kwargs):
        counts[name]+=1
        raise AssertionError('Human Identifier executed during R1: '+name)
    return reject

with ExitStack() as stack:
    for owner,name in ((rt,'_fit_and_replay_commissioning'),(rt.CausalEffectiveGeometryEstimator,'attempt_fit'),
                       (rt.StateResidualBeliefUpdaterV22,'observe_dynamics')):
        counts[name]=0
        stack.enter_context(patch.object(owner,name,blocked(name)))
    try:
        runpy.run_path(str(runtime/'launch.py'),run_name='__main__')
    finally:
        if destination.parent.exists():
            destination.write_text(json.dumps(counts,indent=2))
assert not any(counts.values())
folder=Path(os.environ['P43_DATA'])/'runs'/tag
assert json.loads((folder/'identifier_off.json').read_text())['fit_performed'] is False
status=json.loads((folder/'D_RESULT.json').read_text())
assert status['model_updates_TASK']==0 and status['identifier_residual_updates_TASK']==0
print('zero commissioning and TASK identifier calls; Scientific status',status['status'])

