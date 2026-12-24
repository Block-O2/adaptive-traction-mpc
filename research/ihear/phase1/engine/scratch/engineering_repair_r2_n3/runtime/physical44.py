"""Use the historical non-inferiority implementation and dense MuJoCo samples."""
from pathlib import Path
import sys,os,json
import numpy as np
root=Path(__file__).resolve().parent
data=Path(os.environ['P43_DATA'])
old=root.parent/'single_layer_force_mpc_v01_pilot3_1'
sys.path.insert(0,str(old))
import noninferiority as ni
if not hasattr(np,'trapezoid'):np.trapezoid=np.trapz

def physical(p,baseline):
    d=np.load(p/'dense.npy')
    t=d[:,0]
    f=np.linalg.norm(d[:,1:4],axis=1)
    m=np.linalg.norm(d[:,4:7],axis=1)
    a=np.gradient(d[:,9:11],t,axis=0,edge_order=2)
    j=np.gradient(a,t,axis=0,edge_order=2)
    score=json.loads((p/'scoring/score.json').read_text())
    if baseline:
        z=np.load(p/'native/trace.npz')
        ts=z['stage']=='TASK'
        tracking=z['evaluation_only_human_state_rad_rad_s'][ts,:2]-z['reference_q_rad'][ts]
    else:
        rows=json.loads((p/'D_TRACE.json').read_text())
        tracking=np.array([r['evaluation_only_human_state'][:2] for r in rows])-np.array([r['reference_q_rad'] for r in rows])
    return dict(duration=t[-1]-t[0],mean=np.trapezoid(f,t)/(t[-1]-t[0]),impulse=np.trapezoid(f,t),
                peak=f.max(),moment=m.max(),speed=np.max(abs(np.degrees(d[:,9:11])),axis=0).tolist(),
                acceleration=np.max(abs(np.degrees(a)),axis=0).tolist(),jerk=np.max(abs(np.degrees(j)),axis=0).tolist(),
                force_rate=float(np.max(abs(np.diff(f)/np.diff(t)))),track=np.sqrt(np.mean(np.degrees(tracking)**2,axis=0)).tolist(),
                torque=score['peak_robot_torque_fraction'],scorer=score['pass'],age=score['maximum_plan_activation_age_ms'])
b=root.parent/'single_layer_force_mpc_v01_pilot4_2/B/B_science'
out={'physical':{'B_science':physical(b,True),'B_nominal':physical(data/'B/B_nominal',True)},'comparisons':{}}
for q in (data/'B').iterdir():
    if q.name in out['physical'] or not (q/'scoring/score.json').exists():continue
    if json.loads((q/'scoring/score.json').read_text())['status']=='COMPLETE':
        out['physical'][q.name]=physical(q,True)
reference=ni.profile(b,True)
for p in (data/'runs').iterdir():
    if (p/'D_RESULT.json').exists() and json.loads((p/'D_RESULT.json').read_text())['status']=='COMPLETE':
        out['physical'][p.name]=physical(p,False)
        out['comparisons'][p.name]=ni.ec.compare(ni.profile(p,False),reference)
out['host_comparisons']={}
for tag in out['physical']:
    if not tag.startswith('host_'):continue
    candidate=ni.profile(data/'B'/tag,True)
    reference_host=ni.profile(data/'B/B_nominal',True)
    for profile,name in [(candidate,tag),(reference_host,'B_nominal')]:
        audit=json.loads((data/'measurements'/name/'audit43.json').read_text())
        ok=all(audit[key]==0 for key in ['unowned','actual_torque_mismatch','native_excess','expired_at_install'])
        profile['axes']['HOST_EXECUTION_CAUSAL_VALID']='PASS' if ok else 'FAIL'
    out['host_comparisons'][tag]=ni.ec.compare(candidate,reference_host)
(data/'physical44_final.json').write_text(json.dumps(out,default=float,indent=1))
