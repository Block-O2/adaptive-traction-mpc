"""Cold-run exports. This module only reads closed runs and writes derived data."""
import gzip,json,csv,sys,hashlib
import numpy as np
from pathlib import Path
from gate import read,sh,physical

PEOPLE=['P0'+str(j) for j in range(5)]
OUT=Path('replay')
OUT.mkdir(exist_ok=True)
def cold(p,arm):
    return Path('runs')/('science_'+p+'_'+arm+('_v2' if p=='P00' else ''))
def selection():
    return read('proof/paired_runs.json') if Path('proof/paired_runs.json').is_file() else {}
def runs():
    pairs=selection()
    for i,p in enumerate(PEOPLE):
        for a in ['B16','edge','matched']:
            if a=='matched' and p not in pairs:continue
            yield i,p,a,cold(p,a) if a!='matched' else Path('runs')/pairs[p]
def out(p,a):return OUT/(p+'_'+a+'.npz')
def write(file,rows):
    if len(rows)==0:return
    with open('tables/'+file+'.csv','w',newline='',encoding='utf-8-sig') as f:
        t=csv.DictWriter(f,dict.fromkeys(k for r in rows for k in r))
        t.writeheader()
        t.writerows(rows)
def save(f,d):
    Path(f).write_text(json.dumps(d,indent=1,allow_nan=False,ensure_ascii=False,default=lambda x:x.tolist()))
def col(z,k):return np.asarray([r[k] for r in z])
def get(p,a,r):
    print('export',p,a,r,flush=True)
    d=read(r/'id.json')
    if 'count' not in d:
        assert p=='P01' and a=='edge' and d['plant_end_s']==.00025
        proof=read('proof/first_step.json')
        assert proof['observed_qv_exact']
        np.savez_compressed(out(p,a),source=r.name,time_s=[0,d['plant_end_s']],qpos=[d['q0'],d['post_q']],qvel=[d['v0'],d['post_v']],
                ctrl=[d['ctrl0']],cmd_id=[0],stage=['COMMISSIONING'],replicated_wrench=[v['f'] for v in proof.values() if isinstance(v,dict) and 'f'in v])
        return
    f=r/'native/runtime_artifacts.json'
    with (f.open() if f.exists() else gzip.open(str(f)+'.gz','rt')) as fp:y=json.load(fp)
    w=y['wall_physics']
    if a=='B16':
        m=w['native_states_evaluation_only']
        tq=col(m,'command_torque_nm')
        t=col(m,'time_s')
        q,v=col(m,'qpos_evaluation_only'),col(m,'qvel_evaluation_only')
        receipts=w['command_receipts']
        ix=np.repeat(np.arange(len(receipts)),col(receipts,'native_steps'))
        z=dict(np.load(r/'native/trace.npz',allow_pickle=False))
        u=z['time_s']
        s=z['stage']
        phase=np.where(s=='TASK',z['task_phase'],s)
        ref=np.column_stack([z['reference_'+key] for key in ('q_rad','dq_rad_s','ddq_rad_s2')])
        wrench=np.column_stack([z['physical_cuff_'+key] for key in ('force_world_n','moment_world_nm')])
        refstate=z['evaluation_only_human_state_rad_rad_s']
        estimated=z['estimated_human_state_rad_rad_s']
        sleeve=z['dev_d_measured_sleeve_gap_m']
        physics=read(r/'native/summary.json')['qualification']['true_physics']
    else:
        m=physical(r)
        t,ix,tq=m[:,0],m[:,1].astype(int),m[:,7:13]
        q,v=np.c_[m[:,25:27],m[:,13:19]],np.c_[m[:,27:29],m[:,19:25]]
        receipts=w['command_receipts']
        z=y['trace']
        task=read(r/'D_TRACE.json')
        phases=list(csv.DictReader((r/'clock.csv').open()))
        assert len(phases)==len(task)
        u=np.r_[col(z,'time_s'),col(task,'time_s')]
        phase=np.concatenate([col(z,'stage'),col(phases,'phase')])
        def both(k,l):
            return np.vstack((np.array([r[k] for r in z],float),np.array([r[l] for r in task],float)))
        ref=np.column_stack([both(key+'_ref_'+unit,'reference_'+key+'_'+unit) for key,unit in [('q','rad'),('dq','rad_s'),('ddq','rad_s2')]])
        wrench=np.c_[both('cuff_force_world_n','measured_force_n'),both('cuff_moment_world_nm','measured_moment_nm')]
        refstate=both('truth_state','evaluation_only_human_state')
        estimated=both('estimated_state','estimated_state')
        sleeve=np.r_[[r.get('dev_d_measured_sleeve_gap_m',np.nan) for r in z],col(task,'sleeve_gap_m')].astype(float)
        physics=read(r/'physics.json')
    assert len(tq)==len(ix)==len(q)==len(v)==len(t)
    applied=np.asarray([c['command_torque_nm'] for c in receipts],float)
    print('commands',len(t),len(receipts),ix.min(),ix.max(),abs(applied[ix]-tq).max(),flush=True)
    assert np.array_equal(applied[ix],tq)
    t=np.r_[0.,t]
    q,v=np.vstack([d['q0'],q]),np.vstack([d['v0'],v])
    keep=np.r_[np.diff(u)>1e-8,True]
    u,phase,ref,wrench,refstate,estimated,sleeve=[x[keep] for x in (u,phase,ref,wrench,refstate,estimated,sleeve)]
    assert np.allclose(t,np.arange(len(t))*.00025,rtol=0,atol=1e-9)
    print(u.shape,t[::20].shape,ref.shape,estimated.shape,dict(zip(*np.unique(phase,return_counts=True))),flush=True)
    assert np.array_equal(t[::20],u)
    assert np.allclose(refstate,np.c_[q[::20,:2],v[::20,:2]],atol=1e-10,rtol=0)
    if a!='B16':
        print('wrench',np.max(abs(m[19::20,31:37]-wrench[1:])),flush=True)
        assert np.allclose(m[19::20,31:37],wrench[1:],rtol=0,atol=1e-7)
    assert np.isfinite(wrench).all() and np.isfinite(ref).all()
    np.savez_compressed(out(p,a),source=r.name,time_s=t,qpos=q,qvel=v,ctrl=tq,cmd_id=ix,measurement_s=u,
                       stage=phase,reference=ref,estimated=estimated,wrench=wrench,sleeve_m=sleeve)
    save(OUT/(p+'_'+a+'_monitor.json'),physics)
if __name__=='__main__':
    for i,p,a,r in runs():
        if len(sys.argv)>1 and (p not in sys.argv[1:] and a not in sys.argv[1:]):continue
        if not out(p,a).exists():get(p,a,r)
