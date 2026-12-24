"""Same-owner comparison with the previously certified bridge at the second writer tick."""
from pathlib import Path
import json,sys
import numpy as np
from scipy.stats import spearmanr
P=Path(__file__).resolve().parent
def read(p):return json.loads(p.read_text())
def evaluate(p):
    t=read(p/'D_TRACE.json');dec=read(p/'D_DECISIONS.json');own=read(p/'D_NATIVE_OWNERSHIP.json')
    dense=np.load(p/'dense.npy')
    i0=t[0]['time_s']; previous=None; continuations=[];quality=[];by_phase={}
    for d in dec:
        k=round((d['epoch']-i0)/.005)
        if d['mode']=='MPC' and d['normal_plan_applied'] and k+8<=len(own) and all(u['digest']==d['digest'] for u in own[k:k+8]):
            z=dense[k*20:(k+8)*20+1];f=z[:,1:4];a=z[:,11:13]
            if previous and previous.get('mode')=='MPC' and previous['normal_plan_applied'] and previous['phase']==d['phase'] and abs(d['epoch']-previous['epoch']-.04)<1e-8:
                q,v,acc=[np.array(t[k][n]) for n in ['reference_q_rad','reference_dq_rad_s','reference_ddq_rad_s2']]
                dt=.005
                cq=q+v*dt+acc*(dt**2/2-dt**3/(6*.035))
                cv=v+acc*(dt-dt**2/(2*.035))
                receipt=own[k+1]['receipt_object']
                continuations.append([float(np.max(abs(receipt['q_ref_rad']-cq))),float(np.max(abs(receipt['dq_ref_rad_s']-cv)))])
            quality.append([d['phase'],d['ra'],d['rj'],float(np.sqrt(np.mean((a/np.deg2rad([75,150]))**2))),float(np.sqrt(np.mean((np.diff(a,axis=0)/.00025/np.deg2rad([1875,3750]))**2))),float(np.sqrt(np.mean(np.sum((np.diff(f,axis=0)/.00025)**2,axis=1))))])
        previous=d
    for ph in ['OUTBOUND','RETURN']:
        x=np.array([r[1:] for r in quality if r[0]==ph])
        if len(x)>3:
            def corr(i,j):
                if min(np.ptp(x[:,i]),np.ptp(x[:,j]))==0:return None
                return float(spearmanr(x[:,i],x[:,j]).statistic)
            by_phase[ph]=dict(n=len(x),acc=corr(0,2),jerk=corr(1,3),force_rate=corr(1,4))
    a=np.array(continuations)
    out=dict(n=len(a),changed=int(sum(np.max(a,axis=1)>1e-10)) if len(a) else 0,delta_qv_p50=np.median(a,axis=0).tolist() if len(a) else [],quality=by_phase)
    (p/'quality.json').write_text(json.dumps(out,indent=2))
if __name__=='__main__':
    for tag in sys.argv[1:]:evaluate(P/'runs'/tag)
