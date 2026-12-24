"""Independent checks of changed units, clock lattice and scalar M2 feedback."""
import os,sys,pickle,json
from pathlib import Path
root=Path(__file__).resolve().parent
d=Path(os.environ['P43_DATA'])
sys.path.insert(0,str(root/'controller'))
from baseline import np
from exact_cache import install
from original_exact_sampler import install as sampler
import light_packet as lp
from light_policy import LocalPolicy
import control
from wrench_proxy import model_wrench
from grid43 import Grid
import reference43 as ref
install()
sampler()
inputs=pickle.loads((d/'measurements/sci_reference/inputs.pkl').read_bytes())
results=[]
for ix in (0,15,len(inputs)//2,len(inputs)-3):
    kw=pickle.loads(inputs[ix])
    p,r=LocalPolicy('C3')(**kw)
    x=kw['x']
    q,v,a=kw['observed']
    model=kw['belief'].human_model()
    resid=kw['wrench']-model_wrench(model,q,v,a)
    z=np.array([[.125,-.25]])
    j=z*kw['phase'].sign*kw['limits'].acceleration/control.H
    xyz=control.jets(x,j,control.ticks)
    batch=control.force(model,kw['observed'],kw['wrench'],resid,xyz,'M2')[0]
    prefix=kw['wrench'].copy()
    integral=0.
    base_pd=control.KP*(x.q_rad-q)+control.KD*(x.dq_rad_s-v)
    for i in range(10):
        t=i*.005
        qh=q+v*t+a*t*t/2
        vh=v+a*t
        acc=a+control.KP*(xyz[0][0,i]-qh)+control.KD*(xyz[1][0,i]-vh)-base_pd
        drive=model_wrench(model,qh,vh,acc)+resid
        for u,weight in zip(control.u,control.w):
            f=drive+(prefix-drive)*np.exp(-u*.005/control.TAU)
            integral+=weight*.005*np.linalg.norm(f[:3])
        prefix=drive+(prefix-drive)*np.exp(-.005/control.TAU)
    err=abs(batch-integral/control.H)
    grid=Grid(p.normal)
    gap=max(max(abs(ref.jet(grid.at(i))-ref.jet(p.normal.sample(min(i*.00025,p.normal.duration_s))))) for i in range(grid.count+1))
    entries=[max(abs(ref.jet(s.sample(0))-ref.jet(p.normal.sample(min(i*.005,p.normal.duration_s))))) for i,s in enumerate(p.stops)]
    results.append(dict(ix=ix,M2_mean_force_error_N=err,residual_error=max(abs(resid-kw['residual'])),
        grid_points=grid.count+1,grid_error=gap,entries=len(entries),C2_max=max(entries),
        mechanics_shapes=[list(lp.samples(s).shape) for s in (p.normal,*p.stops)]))
    assert err<1e-9 and gap<1e-10 and len(entries)==11 and max(entries)<1e-10
    assert all(lp.samples(s).shape==(21,3,2) for s in (p.normal,*p.stops))
(d/'contracts44.json').write_text(json.dumps(results,indent=1))
