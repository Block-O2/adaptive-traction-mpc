"""Try the registered continual arm against exactly the frozen moving driver."""
from pathlib import Path
if __name__=='__main__':
    # Record effective coefficients on the existing offer. This observer has no control authority.
    import sys, hashlib
    import numpy as np
    from baseline import setup
    from model_transaction import Offers
    original=Offers.observe
    def measured(self,loc,obs,interface,model):
        before=len(self.records)
        original(self,loc,obs,interface,model)
        if len(self.records)>before and self.offer is not None:
            old=loc['updater']
            self.records[-1].update(beta_delta_norm=float(np.linalg.norm(self.offer.dynamics.beta-old.dynamics.beta)),
                residual_delta_norm=float(np.linalg.norm(self.offer.weights_nm-old.weights_nm)))
    Offers.observe=measured
    p=Path(__file__).with_name('experiment.py')
    src=p.read_text()
    needle="params_live=params();params_live['qualification_case']=case['case']"
    assert src.count(needle)==1
    src=src.replace(needle,needle+";params_live['qualification_arm']='continual_adaptive'")
    exec(compile(src,str(p),'exec'))
