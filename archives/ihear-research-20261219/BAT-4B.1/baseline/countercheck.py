"""Independent reconstruction of rejected writes and prompted recapture."""
from gridreport import rows,write,out
from pathlib import Path
import numpy as np,sys,hashlib,csv,json
from types import SimpleNamespace
def load(p):return json.loads(p.read_bytes())
root=Path('runs')
def evidence(tag):
    p=root/tag
    z=load(p/'exposure.json');t=rows(p/'dwell.csv');x=rows(p/'exposure.csv')
    f=load(p/'physical_proof.json')
    orig=np.load(root/'mini1/front.npz')['data']
    a=np.load(p/'front.npz')['data']
    n=z['t0']
    assert z['end']==n+20 and z['coverage']==20 and z['reset'] and z['entered'] and not z['active']
    assert n+20==len(orig) and len(a)==z['recovered'] and (a[:n]==orig[:n]).all()
    assert np.array_equal(a[n:n+20,7:13],orig[n:n+20,7:13])
    # A sample at n+20 must NOT act at n+20. The preceding 20-step
    # command began at n+19. Its last interval starts at n+38.
    assert np.all(a[n+19:n+39,7:13]==orig[-1,7:13])
    assert np.any(a[n+39,7:13]!=orig[-1,7:13])
    a_detail={int(u['step']):u for u in t}
    start,fork,after=[a_detail[o] for o in (n,n+20,n+40)]
    assert abs(float(start['dwell'])-.015)<1e-10 and start['at_goal']=='True' and fork['at_goal']=='False'
    assert float(after['dwell'])==0 and after['phase']=='CAPTURE' and t[-1]['at_goal']=='True'
    assert abs(float(t[-1]['dwell'])-.02)<1.e-10 and int(t[-1]['step'])==len(a)
    assert f['next_samples']>=24 and f['verified_native_torque']==f['next_samples']*20 and not f['limit_violations']
    assert np.array_equal(a[:,1],[0 if i<19 else (i-19)//20+1 for i in range(len(a))])
    assert np.max(abs(a[n:n+20,30]))<np.deg2rad(600)
    assert np.array_equal(a[n:n+20,1],np.array([int(u['owner']) for u in x]))
    assert np.linalg.norm(a[n+19,27:29]-a[n+18,27:29])>0
    return dict(case=z['case'],trial=tag,source=n,at=n+20,entry=len(a),delay_s=(len(a)-n-20)*.00025,
        max_knee_deg=max(abs(float(u['a2_deg'])) for u in x),v2_loss_deg=np.rad2deg(float(fork['v2'])),
        impulse_body2=float(x[0]['knee']),body9=float(x[0]['link']),last9=float(x[-1]['link']),
        prior_id=int(a[n,1]),prior_steps=19,new_id=int(a[n+19,1]),new_steps=1,
        age_ms=4.75,subsequent_ctrl_delta=float(np.max(abs(a[n+39,7:13]-a[n+19,7:13]))),
        causal_reset=True,task_steps=f['steps'],scope='finite_exposure_short_real_simulation')
def negative(tag):
    p=root/tag
    f=load(p/'negative.json');t=f.pop('event')
    assert (p/'exit').read_text().strip()=='0' and f['actual_end']<=f['first_forbidden'] and f['new_steps']==0
    assert f['revoked'] and f['last_native_id']==f['parent'] and f['resume_blocked'] and not f['stop_claim']
    r=load(p/'receipts.json')
    assert r[-1]['native_steps']==0 if r[-1]['receipt_index']!=f['parent'] else r[-1]['native_steps']<=20
    assert f['unknown']==(f['cause'] in ('lost_ack','wrong_ack','partial','restore'))
    if f['history_last']!=f['parent']:assert f['unknown'] and f['cause'] in ('lost_ack','wrong_ack')
    return dict(trial=tag,**f,**{k:t[k] for k in t if k.endswith('_ns')})
def slot_tests():
    def req(ok,why):
        if not ok:raise RuntimeError(why)
    def build(p):
        s=p.read_text()
        i=s.index('class Slot:');j=s.index('def qualify_slot',i)
        g=dict(require=req)
        exec(s[i:j],g)
        return g['Slot']
    a=[]
    for v in ('mini1','current'):
        slot=build(root/v/'admission.py' if v=='mini1' else out/'admission.py')
        for test in ('new_while_unknown','late_ack_revoked','wrong_ack','reuse','ok'):
            b=slot()
            item=lambda j:SimpleNamespace(parent=j,check=lambda *a:None)
            b.publish(item(10));b.take(10,2,None,None,None)
            try:
                if test=='new_while_unknown':b.publish(item(11))
                elif test=='wrong_ack':b.confirm(10,12)
                elif test=='late_ack_revoked':b.revoke();b.confirm(10,11)
                elif test=='reuse':b.confirm(10,11);b.publish(item(10))
                else:b.confirm(10,11);b.publish(item(11))
                result='ACCEPT'
            except RuntimeError as exc:result=str(exc)
            assert (result=='ACCEPT')==(test=='ok' or v=='mini1' and test in ('late_ack_revoked','new_while_unknown'))
            a.append(dict(test=test,version=v,decision=result,unknown=b.unknown,revoked=b.revoked))
    return a
def revisit():
    a=[]
    source=root/'rz2'
    p=np.load(source/'physical.npy');q=np.load(source/'external/native.npz')
    for tag in ('rz0','rz1','rz2'):
        b=root/tag
        assert np.array_equal(p,np.load(b/'physical.npy'))
        z=np.load(b/'external/native.npz')
        for k in q:assert np.array_equal(q[k],z[k]),k
        n=load(b/'project.json')['final_interface_records']
        d=load(b/'grid.json')['last_step']
        a.append(dict(tag=tag,world_steps=d,records=n,extra=n-d-1,
            native_track_and_stop_identical=True,ordered=(tag=='rz2')))
    return a
if __name__=='__main__':
    tests=[negative('nt'+str(i)) for i in range(14) if i!=11]
    assert len(set(a['cause'] for a in tests))==13
    write(out/'negative.csv',tests)
    write(out/'regression.csv',slot_tests())
    write(out/'dwell.csv',[evidence('px'+k) for k in ('P7','N7','P6','L0','R0','L1','R1')])
    write(out/'revisit.csv',revisit())
    print('13 live denials, 7 measured reversals of dwell, all 3 parking trajectories compared')
