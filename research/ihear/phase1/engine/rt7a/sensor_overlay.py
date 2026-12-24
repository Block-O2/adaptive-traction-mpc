"""Test input generator. Leave the control sensor, logger and physics untouched."""
import copy,json,os
from pathlib import Path
import numpy as np
import controller,tap_c1
spec=json.loads(Path(os.environ['CL_RUN'],'overlay.json').read_bytes())
original=tap_c1.Tap.push
def inject(self,k,f):
    if spec['start']<=k<spec['start']+spec['n']:
        f=copy.copy(f)
        m=f.meas=copy.copy(f.meas)
        a,b,c=spec['delta']
        object.__setattr__(m,'cuff_force_vector_n',m.cuff_force_vector_n+np.array([a,0.,b]))
        object.__setattr__(m,'cuff_moment_vector_nm',m.cuff_moment_vector_nm+np.array([0.,c,0.]))
    return original(self,k,f)
tap_c1.Tap.push=inject
if __name__=='__main__':controller.simulate()
