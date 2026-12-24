"""No stepping. Compare independent vectorization with loaded Stage 4 and stage 5 APIs."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path('providers').resolve()))
import lab
import numpy as np
import mechanics as m
import inspect,importlib
z=np.load('data/anchor.npz')['z'][::193]
q,v,a=np.split(z[:,25:31],3,axis=1)
tau=sum(m.terms(q,v,a).values())
W=m.allocate(q,tau)
def maximum(x,y):return abs(np.array(x)-np.array(y)).max()
def run():
    errors={'allocation_N_Nm':maximum(W,[lab.alloc.allocate(t,x,lab.human)['wrench_world'] for x,t in zip(q,tau)]),
            'surface_N_Nm':maximum(m.P,lab.alloc.surface_model.minimum_norm_operator),
            'geometry_m':maximum(m.margins(q),np.array(list(lab.world.ENV.margins(q).values())).T),
            'raw_tau_Nm':maximum(tau,m.measured_tau(q,z[:,31:37]))}
    print(errors)
    from traction_mpc_stage3 import human
    print([k for k in dir(human) if not k.startswith('_')])
    for k in ['inverse_dynamics','human_inverse_dynamics']:
        if hasattr(human,k):
            fn=getattr(human,k);print(k,inspect.signature(fn))
            if len(inspect.signature(fn).parameters)==4:
                errors['inverse_Nm']=maximum(tau,[fn(x,y,u,lab.human) for x,y,u in zip(q,v,a)])
    Path('checks/model_api.json').write_text(json.dumps(dict(samples=len(q),errors=errors),indent=1))
    assert max(errors.values())<1e-8
if __name__=='__main__':run()
