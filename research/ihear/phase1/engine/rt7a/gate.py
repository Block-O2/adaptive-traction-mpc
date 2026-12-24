import numpy as np, json,hashlib,csv,gzip,os
from pathlib import Path
def read(p):return json.loads(Path(p).read_bytes())
def physical(p):
    a=np.load(p/'front.npz')['data']
    if (p/'physical.npy').exists():
        b=np.load(p/'physical.npy')
        a=np.vstack((a,b[1:]))
    return a
def sh(a):return hashlib.sha256(a.tobytes()).hexdigest()
def gate():
    a,b=[Path('runs')/n for n in ['science_P00_edge_v2','reference_P00_edge']]
    aa,bb=physical(a),physical(b)
    ref=read('../BAT-4B.4-D/baseline/manifest.json')
    c=read('scores/science_P00_B16_v2.json')
    orig=read(Path(os.environ['BL0'])/'scores/raw0.json')
    d=read(a/'id.json');e=read(b/'id.json');f=read('runs/science_P00_B16_v2/id.json')
    checks=dict(B16=c['valid'] and c['hashes']==orig['hashes'],equal_start=all(d[k]==e[k]==f[k] for k in ['q0','v0','ctrl0','neutral','prior_sha','measuring','estimator_source']),
       equal_fit=d['entry_sha']==d['fit_sha']==e['fit_sha']==d['end_sha']==e['end_sha'],
       live=d['count']>1 and d['unchanged'] and d['model_sha']==d['active_model_sha']==d['contract_model_sha'],
       python=read(b/'core.json')['fallback']==2394,cpp=read(a/'core.json')['native']==2394,
       physics=aa.shape==bb.shape==(88840,37) and aa.tobytes()==bb.tobytes(),
       complete=read(a/'D_RESULT.json')==read(b/'D_RESULT.json') and read(a/'shutdown.json')['status']=='COMPLETE')
    for n,keys in [('D_TRACE.json','estimated_state reference_q_rad reference_dq_rad_s reference_ddq_rad_s2 phase time_s measured_force_n measured_moment_nm'),('receipts.json','command_torque_nm q_ref_rad dq_ref_rad_s validation_state task_phase native_steps parent reference_version'),('plans.csv','k kind phase source origin digest')]:
        load=lambda t:read(t/n) if n.endswith('json') else list(csv.DictReader((t/n).open()))
        x,y=load(a),load(b)
        if n=='receipts.json':x,y=x[1:],y[1:]
        for k in keys.split():checks[n+'/'+k]=[r[k] for r in x]==[r[k] for r in y]
    result=dict(checks=checks,edge_sha=sh(aa),python_sha=sh(bb),historical_off=ref['physics'],matches_legacy_off=sh(aa)==ref['physics'],b16=c['hashes'],samples=[f['count'],d['count']],passed=all(checks.values()))
    Path('proof/P00.json').write_text(json.dumps(result,indent=2))
    print(result['passed'],[k for k,v in checks.items() if not v])
    assert result['passed']
if __name__=='__main__':gate()
