"""Independent replay-free verification and frozen scorer. Never import a controller for its commands."""
from evidence import source_for
import sys,os,csv,json,hashlib,shutil
from pathlib import Path
import numpy as np
from collections import Counter
root=Path(os.environ['CL_RUN'])
old=Path('../scratch/engineering_repair_r2_n3/runtime').resolve()
sys.path.insert(0,str(old))
import score
dt=.00025
def get(p,n):return json.loads((p/(n+'.json')).read_bytes())
def dump(p,n,obj):
    (p/(n+'.json')).write_text(json.dumps(obj,ensure_ascii=False,indent=1,allow_nan=False,default=lambda x:x.tolist() if hasattr(x,'tolist') else str(x)))
def csvs(p,n):
    with open(p/(n+'.csv')) as f:return list(csv.DictReader(f))
def tab(p,n,rows):
    if not rows:return
    with open(p/(n+'.csv'),'w') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for x in rows for k in x)));w.writeheader();w.writerows(rows)
def q(values):
    v=np.asarray(values)
    return dict(n=len(v),**dict(zip(['min','mean','p50','p95','p99','max'],[min(v),np.mean(v),*np.percentile(v,[50,95,99,100])])))
def norm(a):return np.linalg.norm(a,axis=1)
def rms(a):return np.sqrt(np.mean(a*a))
def metrics(tag,a,changes,tor,lim):
    F=norm(a[:,31:34]);M=norm(a[:,34:37])
    rv=np.rad2deg(a[:,19:25]);ha=np.rad2deg(a[:,29:31])
    tr=[('OUTBOUND',0)]+[(e['new'],round((e['time_s']-a[0,0])/dt)) for e in changes if e['event']=='PHASE_CHANGE']
    split=[(s,i,j) for (s,i),j in zip(tr,[r[1] for r in tr[1:]]+[len(a)-1])]+[('TASK',0,len(a)-1)]
    rows=[]
    for phase,i,j in split:
        if j-i<40:continue
        z=slice(i,j+1)
        k=tor[i//20:(j+19)//20];du=np.diff(k,axis=0)
        hj=np.diff(ha[z],axis=0)/dt;rj=np.diff(rv[z],n=2,axis=0)/dt**2
        rows.append(dict(tag=tag,stage=phase,start=i*dt,end=j*dt,T=(j-i)*dt,
         JF=np.trapezoid(F[z],dx=dt),Fpeak=max(F[z]),Fmean=np.trapezoid(F[z],dx=dt)/((j-i)*dt),
         JM=np.trapezoid(M[z],dx=dt),Mpeak=max(M[z]),F_rate_rms=rms(norm(np.diff(a[z,31:34],axis=0))/dt),
         hjerk_rms=rms(hj),hjerk_max=np.max(abs(hj)),rjerk_rms=rms(rj),rjerk_max=np.max(abs(rj)),
         dtau_rms=rms(du),dtau_max=np.max(abs(du)),torque_d2_rms=rms(np.diff(k,n=2,axis=0)) if len(k)>2 else None,
         torque_peak_fraction=np.max(abs(a[z,7:13])/lim),shank_mm=np.min(a[z,3])*1000,gap_mm=np.min(a[z,2:7])*1000))
    return rows
def verify(tag):
    src=source_for(tag);dest=root/tag;dest.mkdir()
    base=Path('../BAT-3C.2/evidence/D5b/runs/B');spec=get(base,'identity')
    lim=np.array(spec['torque'])
    if (src/'limits.json').exists():assert np.array_equal(lim,get(src,'limits')['torque'])
    p=np.load(src/'physical.npy')
    rec=get(src,'receipts');signals=get(src,'D_TRACE');r=get(src,'D_RESULT');U=get(src,'D_EVENTS')
    L=csvs(src,'latency');plans=csvs(src,'plans');links=get(src,'history_windows')
    n=r['ticks'];m=r['m'];start=rec[0]['effect_step']+20-m
    print(tag,r)
    assert r['status'] in ('PREFIX_COMPLETE','COMPLETE') and n==len(rec)-1==len(L)-1==len(links)==len(signals)-1
    assert len(p)==20*n+1 and np.max(abs(np.diff(p[:,0])-dt))<1e-12
    assert np.array_equal(p[::20,25:29],[x['evaluation_only_human_state'] for x in signals])
    assert np.array_equal(p[::20,0],[x['time_s'] for x in signals])
    assert np.array_equal(p[::20,13:19],[x['robot_q_rad'] for x in signals])
    assert np.array_equal(p[::20,19:25],[x['robot_dq_rad_s'] for x in signals])
    assert all(x['capture']==int(y['source_ns']) for x,y in zip(signals,L))
    allu=np.array([w['command_torque_nm'] for w in rec]);tor=allu[1:]
    baseid=rec[0]['receipt_index'];idx=p[1:,1].astype(int)-baseid
    assert np.array_equal(idx,(np.arange(20*n)-m)//20+1)
    assert np.array_equal(allu[idx],p[1:,7:13])
    assert rec[-1]['native_steps']==20-m and rec[-1]['cancelled_tail']==m
    assert np.isfinite(p).all() and np.min(p[:,2:7])>=0
    errors=[];versions=[]
    for k,(v,w,s,row,a) in enumerate(zip(rec,rec[1:],signals,L,links)):
        assert w['parent']==v['receipt_index']==baseid+k and v['end_physics_s']==w['start_physics_s']
        assert w['applied'] and w['effect_step']==start+k*20+m and w['source_step']==start+k*20
        assert w['source_capture_ns']==s['capture'] and w['source_sample_time_s']==s['time_s']
        assert w['validation_state']==s['estimated_state'] and w['q_ref_rad']==w['validation_reference_q_rad']
        assert w['dq_ref_rad_s']==w['validation_reference_dq_rad_s']
        # D_TRACE records the previous plan at the sample boundary, before an
        # accepted new plan. Receipts carry its independently evaluated right jet.
        if w['q_ref_rad']!=s['reference_q_rad']:
            assert any(int(x['k'])==k for x in plans) and w['lease_id']!=v.get('lease_id')
            assert max(abs(np.subtract(w['q_ref_rad'],s['reference_q_rad'])))<=1.e-10
        assert w['dq_ref_rad_s']==s['reference_dq_rad_s'] and w['stage1g_reference_acceleration_rad_s2']==s['reference_ddq_rad_s2']
        assert w['supervisor_mode']=='TRACK' and w['lease_id']==int(row['owner'])
        assert v['native_steps']==20 and w['start_physics_s']==p[20*k+m,0]
        assert int(row['candidate_ns'])<=int(row['writer_ns'])<=int(row['available_ns'])<=w['apply_ns']<=int(row['ack_ns'])
        if row.get('sampled_parent'):
            assert m==20 and v['receipt_index']==int(row['sampled_parent'])==int(p[(k+1)*20,1])
            assert int(row['veto_source_ns'])<=signals[k+1]['capture']==int(row['sampled_ns'])<=int(row['veto_read_ns'])<=w['permit_ns']
            assert int(row['ack_ns'])<=int(L[k+1]['begin_ns'])
        else:assert int(row['ack_ns'])<signals[k+1]['capture']
        c=[x for x in a['contributions'] if x['weight']>1e-8]
        assert [x['receipt_index'] for x in c]==([baseid+k-1] if m==20 else [baseid+k-1,baseid+k])
        wt=np.array([1.]) if m==20 else np.array([m/20,1-m/20])
        assert np.max(abs(np.array([x['weight'] for x in c])-wt))<1e-9
        if k:
            assert all(x['force']==y['selected_command_force_total_n'] and x['moment']==y['selected_command_moment_total_nm']
                and x['point']==y['command_source_robot_point_m'] for x,y in zip(c,[rec[k-1],rec[k]]))
        F=np.array([x['force'] for x in c]);M=np.array([x['moment'] for x in c])
        M+=np.cross(np.array([x['point'] for x in c])-a['current_causal_human_point_m'],F)
        errors.append(np.max(abs(np.r_[wt@F-a['averaged_command_force_n'],wt@M-a['averaged_command_moment_nm']])))
        versions.append(((k-int(row['source_plan']))*20+m,(k-int(row['origin']))*20+m))
    assert max(errors)<1.e-7 and max(z[0] for z in versions)<400
    dump(dest,'audit',dict(steps=len(idx),verified_current_history=n,window_error=max(errors),current_ms=q(np.array(versions)[:,0]*.25),
            provenance_ms=q(np.array(versions)[:,1]*.25),kinds=Counter(c['kind'] for c in plans),tail=20-m))
    # Command regularity uses the actually carried intervals, not a zero-step terminal cancellation.
    ms=metrics(tag,p,U,allu[:-1] if m==20 else tor,lim)
    tab(dest,'metrics',ms);print(ms[-1])
    requests=[]
    for row in [dict(k='0',source='0',idx='0',kind='entry',origin='0')]+plans:
        k=int(row['k']);sr=int(row['source']);s=signals[sr];w=rec[k+1]
        if k:assert row['digest']==w['lease_sha'] and int(row['capture'])==s['capture'] and int(row['static'])<=w['apply_ns']
        requests.append(dict(request_id=int(row['idx']),stage='STAGE1G_BAT_REVIEW',source_sample_time_s=s['time_s'],sensor_capture_ns=s['capture'],
           asynchronous=bool(k),outcome='ACTIVATED',activation_ns=w['apply_ns'],activation_age_ms=(w['apply_ns']-s['capture'])*1.e-6,
           root_capture_ns=signals[int(row['origin'])]['capture'],source_physical_age_ms=1000*(w['start_physics_s']-s['time_s']),kind=row['kind']))
    for file in ('D_RESULT','D_TRACE','D_EVENTS'):shutil.copyfile(src/(file+'.json'),dest/(file+'.json'))
    dump(dest,'native_metrics',dict(true_physics=get(src,'physics'),torque_fraction=float(np.max(abs(p[1:,7:13])/lim)),requests=requests))
    case=next(c for c in score.registered() if c['sha256']==get(base,'scoring/score')['registered_case_sha256'])
    v=score.score(dest,case)
    print('score',v['status'],v['pass'],[k for k,x in v['conditions'].items() if not x])
    dump(dest,'evaluator',dict(path=str(score.LOC),sha256=hashlib.sha256(score.LOC.read_bytes()).hexdigest(),
             adapter=str(score.__file__),sha256_adapter=hashlib.sha256(Path(score.__file__).read_bytes()).hexdigest()))
    profile=[]
    for name,a,b in [('d5','stop_ns','d5_ns'),('D5_cpu','d5_cpu_start','d5_cpu_end'),('safety','d5_ns','candidate_ns'),
                 ('ready','source_ns','candidate_ns'),('remaining_physics','candidate_ns','final_ns'),
                 ('final_checks','final_ns','writer_ns'),('writer','writer_ns','available_ns'),
                 ('commit','available_ns','ack_ns'),('period','source_ns','end_ns')]:
        profile.append(dict(metric=name,**q([(int(x[b])-int(x[a]))*1e-6 for x in L[:-1]])))
    tab(dest,'performance',profile)
    return ms
if __name__=='__main__':
    out=[]
    for name in sys.argv[1:]:out.extend(verify(name))
    tab(root,'metrics',out)
