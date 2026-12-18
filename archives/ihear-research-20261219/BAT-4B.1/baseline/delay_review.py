"""Audit timed loaded branches without bypassing the original A.5 refusal.
No replacement of the qualified score. No application of any command.
"""
from evidence import source_for
import csv,sys,os,json
from pathlib import Path
import numpy as np
from window_cost import table
L=json.loads(Path('../scratch/engineering_repair_r2_bcd/evidence/qualified/runs/approach345/D_HANDOFF.json').read_bytes())['all_limits']
a0=np.asarray(L['task_joint_acceleration_limit_rad_s2'])
v0=np.asarray(L['task_joint_velocity_limit_rad_s'])
def summary(k):
    folder=source_for(k)
    for rec in csv.DictReader(open(folder/'delayed.csv')):
        d=int(rec['delay']);label=rec['case']
        p=folder/(label.replace(':','_')+'_d'+str(d)+'_b'+str(int(10*float(rec['beta']))))
        with np.load(p/'native.npz') as f:a={key:f[key] for key in f.files}
        meta=json.loads((p/'trial.json').read_bytes())
        t=a['time'][20:]
        assert t[0]==meta['trigger'] and np.max(abs(np.diff(t)-.00025))<=1e-10
        z=meta['writes']
        if d:assert "r['source']==r['start']" in (p/'assessor_refusal.txt').read_text()
        i=20
        for x in z:
            assert x['sample_step']==i-d and x['source']==x['cuff_time']==a['time'][i-d] and x['start']==a['time'][i]
            j=i+x['steps']
            assert 0<x['steps']<=20 and np.all(a['torque'][i+1:j+1]==x['torque']) and np.all(a['receipt'][i+1:j+1]==x['id'])
            i=j
        assert i==len(t)+19
        b=np.abs(a['human_a'][20:]);v=np.abs(a['human_v'][20:])
        f=np.linalg.norm(a['wrench'][20:,:3],axis=1)
        m=np.linalg.norm(a['wrench'][20:,3:],axis=1)
        r=dict(source=k,case=label,beta=rec['beta'],delay=d,ms=.25*d,
               status=rec['score'],failure=meta['failure'],steps=len(t)-1,last=t[-1]-t[0],peak_F=max(f),peak_M=max(m),
               min_shank_mm=float(rec['calibrated_shank'])*1000,
               all_accel_within=int(np.all(b<=a0)),all_velocity_within=int(np.all(v<=v0)),hold=rec['hold'])
        for j,ax in enumerate(['hip','knee']):
            r[ax+'_a_bound']=a0[j];r[ax+'_max_a']=np.max(b[:,j]);r[ax+'_a_fraction']=max(b[:,j])/a0[j]
            r[ax+'_a_t']=np.argmax(b[:,j])*.00025
            r[ax+'_max_v']=np.max(v[:,j]);r[ax+'_v_fraction']=max(v[:,j])/v0[j]
        yield r
if __name__=='__main__':
    y=[]
    for k in sys.argv[1:]:
        y.extend(summary(k))
    table('axis_summary',y)
    print(len(y),'largest hip/knee fractions',max(x['hip_a_fraction'] for x in y),max(x['knee_a_fraction'] for x in y))
    print(sum(x['all_accel_within'] for x in y),'acceleration values within; still fail the receipt equality with nonzero delay')
