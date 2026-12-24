"""Offline state-loss checks. Each state has one extremal mathematical motion."""
import hashlib,json,pickle,sys
from pathlib import Path
from types import SimpleNamespace
import numpy as np

root=Path(__file__).resolve().parent
sys.path[:0]=[str(root/'runtime/controller'),str(root/'runtime')]
import baseline
from frozen_commissioning import INPUTS, INPUT_SHA
from local_shank import shank_state
from period44 import H
from physical_candidate import gap_bounds

out=root/'evidence'
out.mkdir(exist_ok=True)
archive=root.with_name('engineering_repair_r2_n1')/'evidence/continuous_domain.json'
old=json.loads(archive.read_bytes())
raw=INPUTS.read_bytes()
assert hashlib.sha256(raw).hexdigest()==INPUT_SHA
ctx=pickle.loads(pickle.loads(raw)[0])
env=ctx['scheduler'].clearance_evaluator.envelope
limits=ctx['limits']
rom=np.array(old['actions'][0]['rom'])
V,A=limits.velocity,limits.acceleration
g=env.geometry
L,S=g.thigh_length_m,env.shank_length_upper_m
assert (g.plane_x_world[2],g.plane_z_world[2])==(0.,1.)

def sample(q,v,a):
    return SimpleNamespace(q_rad=np.array(q),dq_rad_s=np.array(v),ddq_rad_s2=np.array(a))

def reference(x,t):
    # Integrate the two acceleration hat functions analytically, independent
    # of the runtime's position evaluators and time selection.
    t=np.atleast_1d(t)[:,None]
    u=np.minimum(t,H)
    b=np.array([A[0],-A[1]])
    k=(b-x.ddq_rad_s2)/H
    coast=np.maximum(t-H,0)
    q=x.q_rad+x.dq_rad_s*t+b*t*t/2+(x.ddq_rad_s2-b)*(u*t-u*u/2-
        (t*u*u/2-u**3/3)/H)
    v=x.dq_rad_s+x.ddq_rad_s2*u+.5*k*u*u+coast*b
    return q,v

def check(x,sign):
    d=shank_state(x,env,limits,rom,sign)
    # Independent directional derivatives on a quadratic test jet.
    eps=1.e-4
    vals=env.margins(np.array([x.q_rad+x.dq_rad_s*t+x.ddq_rad_s2*t*t/2
                               for t in (-eps,0,eps)]))['distal_shank_m']
    if abs(np.sin(x.q_rad[0]-x.q_rad[1]))>2*sum(V)*eps:
        np.testing.assert_allclose((vals[2]-vals[0])/(2*eps),d['g_dot_m_s'],atol=6e-8,rtol=0)
        np.testing.assert_allclose((vals[2]+vals[0]-2*vals[1])/eps**2,d['g_ddot_m_s2'],atol=1e-6,rtol=0)
    if d['method']!='state_loss_bound':
        assert d['D_g_m']==0
        return dict(runtime=d)
    T=d['time_s']
    t=np.linspace(0,T,2001)
    poses,speeds=reference(x,t)
    moves=t[:,None]*sign*V
    lower=np.maximum(x.q_rad+np.minimum(0,moves),rom[:,0])
    upper=np.minimum(x.q_rad+np.maximum(0,moves),rom[:,1])
    relaxed=np.clip(poses,lower,upper)
    gaps=env.margins(relaxed)['distal_shank_m']
    np.testing.assert_allclose(gaps[-1],d['optimistic_gap_m'],atol=1e-14,rtol=0)
    dense_loss=max(0,d['g_m']-min(gaps))
    assert d['D_g_m']<=dense_loss+1e-14
    # Check extrema of speed analytically across [0,T]. Directed speeds
    # then make the endpoints sufficient for ROM. This only establishes
    # attainability through T for the stated local reference constraints.
    b=np.array([A[0],-A[1]])
    k=(b-x.ddq_rad_s2)/H
    roots=np.divide(-x.ddq_rad_s2,k,out=np.zeros(2),where=k!=0)
    times=np.r_[0,T,min(T,H),np.clip(roots,0,min(T,H))]
    pq,pv=reference(x,times)
    admissible=bool(np.all(sign*pv>=0) and np.all(abs(pv)<=V) and
                    np.all(pq>=rom[:,0]) and np.all(pq<=rom[:,1]))
    upper_loss=None
    if admissible:
        gmin=gap_bounds(env,poses,V,A,T/2000)['distal_shank_m']
        upper_loss=max(0,d['g_m']-gmin)
        assert d['D_g_m']<=upper_loss+1e-14
    return dict(runtime=d,extreme_locally_admissible=admissible,dense_envelope_loss_m=dense_loss,
                attainable_loss_upper_m=upper_loss,grid_step_s=T/2000)

if __name__=='__main__':
    rows=old['actions']
    nominal={}
    for label,i in [('state_250',5),('state_200_and_end_of_original_150',4),('start_150',3)]:
        nominal[label]=check(sample(*rows[i]['reference']),np.ones(2))
    x=sample(*rows[3]['reference'])
    j=np.array(old['alternative_reference_only'][0]['j'])
    alternate=sample(x.q_rad+H*(x.dq_rad_s+H*(x.ddq_rad_s2/2+H*j/6)),
                     x.dq_rad_s+H*(x.ddq_rad_s2+H*j/2),x.ddq_rad_s2+H*j)
    np.testing.assert_allclose(alternate.q_rad,old['alternative_reference_only'][0]['end_q'],atol=1e-15,rtol=0)
    nominal['end_of_alternative_150']=check(alternate,np.ones(2))
    assert nominal['state_250']['runtime']['margin_m']<0
    assert nominal['state_200_and_end_of_original_150']['runtime']['margin_m']<0
    assert nominal['end_of_alternative_150']['runtime']['margin_m']>0
    assert nominal['start_150']['runtime']['margin_m']>=0
    # Broad, seeded offline state sample; no simulation, action search or tuning.
    rng=np.random.default_rng(2042)
    examples=[]
    for i in range(512):
        q=rng.uniform(rom[:,0],rom[:,1]) if i%2 else np.array([rng.uniform(.065,.18),rng.uniform(.13,.32)])
        sg=np.array([1.,1.]) if i%4<2 else np.array([-1.,-1.])
        s=sample(q,sg*V*rng.random(2),A*rng.uniform(-1,1,2))
        rec=check(s,sg)
        examples.append(dict(q=q.tolist(),v=s.dq_rad_s.tolist(),a=s.ddq_rad_s2.tolist(),sign=sg.tolist(),**rec))
    result=dict(status='PASS',archive_sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),
                known=nominal,offline_states=examples)
    (out/'gate_a.json').write_text(json.dumps(result,indent=1,allow_nan=False))
    for k,r in nominal.items():print(k,r)

