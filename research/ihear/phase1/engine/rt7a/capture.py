"""Post-shutdown audit, native extremes and phase metrics. No control imports."""
import numpy as np, csv,sys,hashlib
from matrix import locked,read,Path,csvsave,dump,digest,C
plan=locked()
lim=read('data/limits.json')
vmax=np.deg2rad([45.,75.]);amax=np.deg2rad([300.,600.])
goal=np.deg2rad([120.,120.]);start=np.deg2rad([5.,10.])
def peak(x):return float(np.max(abs(x)))
def mag(x):return np.linalg.norm(x,axis=-1)
def rms(x):return float(np.sqrt(np.mean(mag(x)**2)))
def rows(f):return list(csv.DictReader(f.open(encoding='utf-8-sig')))
def column(z,k):return np.array([a[k] for a in z])
def first(x):
    i=np.flatnonzero(x)
    return i[0] if len(i) else None
def hash_array(a):return hashlib.sha256(a.tobytes()).hexdigest()
def modelH(m):
    g=m['effective_geometry']
    return np.r_[np.array(g['origin_world_m'])[[0,2]]+g['hip_plane_m'],g['thigh_length_m'],g['knee_to_cuff_in_cuff_m'][0]]
def metrics(tag,part,x,ref,rec,w,cl,truth,limits):
    q=x[:,25:27];v=x[:,27:29]
    ff=x[:,31:34];mm=x[:,34:37]
    delta=np.diff(x[:,0])
    assert peak(delta-.00025)<1e-10 and np.isfinite(x).all()
    dt=np.diff(x[::20,0])
    iq=ref.shape[0]
    assert len(dt)==iq and len(rec)==iq
    e=np.degrees(q[:-1:20]-ref)
    v5=v[::20]
    a=np.diff(v,axis=0)/delta[:,None]
    a5=np.diff(v5,axis=0)/dt[:,None]
    j5=np.diff(a5,axis=0)/((dt[1:]+dt[:-1])*.5)[:,None]
    j025=np.diff(a,axis=0)/.00025
    gap=truth['H'][1]+truth['H'][2]*np.sin(q[:,0])+np.minimum(0,truth['shank']*np.sin(q[:,0]-q[:,1]))-.045-.012
    assert peak(gap-x[:,3])<2e-9
    rq=x[:,13:19];bound=np.array(truth['robot_limits'])
    d=dict(run=tag,part=part,from_s=x[0,0]-1.005,seconds=dt.sum(),JF=mag(ff[:-1:20])@dt,JM=mag(mm[:-1:20])@dt,
        sensed_JF=mag(w[:,:3])@dt,sensed_JM=mag(w[:,3:])@dt,tracking=rms(e),
        ack_tracking=rms(np.degrees(q[:-1:20]-rec)),hip_RMS=np.sqrt(np.mean(e[:,0]**2)),knee_RMS=np.sqrt(np.mean(e[:,1]**2)),
        jerk5=rms(j5) if iq>1 else None,jerk025=rms(j025),jerk_peak=max(mag(j5)) if iq>1 else None,
        Fmax=max(mag(ff)),Mmax=max(mag(mm)),min_clearance_mm=x[:,2:7].min()*1000,
        shank_mm=gap.min()*1000,sleeve_mm=x[:,4].min()*1000,command_min_mm=cl.min()*1000,
        robot_torque_ratio=peak(x[:,7:13]/limits['torque']),robot_v_ratio=peak(x[:,19:25]/limits['robotv']),
        speed_ratio=peak(v/vmax),acc_ratio=peak(x[:,29:31]/amax),fd_acc_ratio=peak(a/amax),
        robot_ROM_outside=int(np.sum(np.any((rq<bound[:,0])|(rq>bound[:,1]),axis=1))),
        ROM_outside=int(np.sum(np.any((q<0)|(q>np.deg2rad(125)),axis=1))),
        end_hip=np.degrees(q[-1,0]),end_knee=np.degrees(q[-1,1]),end_speed=peak(np.degrees(v[-1])))
    d['physical_ok']=int(d['ROM_outside']==d['robot_ROM_outside']==0 and d['min_clearance_mm']>=0 and max(
        d['Fmax']/200,d['Mmax']/60,d['robot_torque_ratio'],d['robot_v_ratio'],d['speed_ratio'],d['acc_ratio'],d['fd_acc_ratio'])<=1)
    if part=='HOLD':
        d.update(hold_error=peak(np.degrees(q-goal)),hold_speed=peak(np.degrees(v)))
    return d
def check_plant(tag,x):
    b=plan['bodies'][plan['jobs'][tag]['person']]
    m=np.array([7.425*b['mass1'],4.5*b['mass2']])
    l=np.array([.43688*b['L1'],.40076*b['L2']])
    c=l*[.433*b['com1'],.43*b['com2']]
    I=m*(l*.3*[b['gyr1'],b['gyr2']])**2
    k=[b['k1'],b['k2']];r=np.deg2rad([b['rest1'],b['rest2']]);d=[b['d1'],b['d2']]
    w=I[1]+m[1]*c[1]**2
    beta=np.r_[I[0]+m[0]*c[0]**2+m[1]*l[0]**2+w,w,l[0]*m[1]*c[1],9.81*(m[0]*c[0]+m[1]*l[0]),9.81*m[1]*c[1],k,k*r,d]
    for field,v in dict(mass=m,com=c,inertia=I,H=[0.,.0621,l[0],l[1]*.72],beta=beta,
            shank=l[1],rest=r,stiffness=k,damping=d).items():
        np.testing.assert_allclose(x[field],v,atol=1e-9,rtol=0,err_msg=tag+'/'+field)

def capture(tag,label):
    r=Path('runs')/label/tag
    version=Path('versions')/label
    j=plan['jobs'][tag]
    h=read(r/'source.json')
    assert h['lock']==digest('lock.json') and h['label']==label and h['sources']==read(version/'manifest.json')['sources']
    assert read(r/'job.json')==j and all(digest(version/k)==v for k,v in h['sources'].items())
    rec=dict(label=label,run=tag,group=j['group'],person=j['person'],pair=j['pair'],complete=0,entered=0)
    readif=lambda s:read(r/(s+'.json')) if (r/(s+'.json')).exists() else {}
    a=readif('assembly');t=readif('evaluation');u=readif('static')
    sd=readif('shutdown');err=readif('first_error')
    assert sd and sd['reaped'] and not sd['active'] and not sd['new_steps'] and sd['lane_closed'],(tag,sd)
    rec.update(steps=sd['step'],stop_world_s=sd['step']*.00025,secondary=len(sd['secondary']),reason=err.get('message',''),
        stage='ASSEMBLY',status='STOP',entry_steps=min(sd['step'],4020))
    if t:check_plant(tag,t)
    if not a:return rec,[]
    rec.update(initial_a_ratio=peak(np.array(a['acc'][:2])/amax),initial_force=mag(a['wrench'][:3]),
          initial_residual=peak(np.array(a['residual'])),contact=a['contacts'],state_sha=digest(r/'assembly.json'))
    if not u:return dict(rec,stage='STATIC_FIT'),[]
    b=u['model'];s=u['static']
    assert not b['deployable_truth_consumed'] and b['sequence']==1 and not any(b[k] for k in
      ['dynamics_sample_count','residual_update_count','accepted_beta_update_count']) and not np.any(b['state_residual_weights_nm'])
    assert u['prior']==read(C/'runs/full_P00/static.json')['prior']
    assert not j['history'] and b==s and not (r/'input_snapshot.json').exists()
    calc=u['calculation']
    rec.update(mu=calc['loading'],ell=calc['reach'],load_residual=mag(calc['unexplained']),
        static_H_mm=1000*mag(modelH(s)-t['H']),model_H_mm=1000*mag(modelH(b)-t['H']),
        static_L_error_mm=(modelH(s)[2]-t['H'][2])*1e3,static_s_error_mm=(modelH(s)[3]-t['H'][3])*1e3,
        static_hip_z_error_mm=(modelH(s)[1]-t['H'][1])*1e3)
    if (r/'edge_checks.json').exists():
        checks=readif('edge_checks')
        if checks:
            rec.update(first_pred_hip=checks[0]['check']['predicted_a'][0],first_pred_knee=checks[0]['check']['predicted_a'][1],
                       support_final_check=checks[-1]['decision'],support_pred_ratio=peak(column([z['check'] for z in checks],'predicted_a')/amax))
    if (r/'front.npz').exists() and (r/'zero.json').exists():
        front=np.vstack((np.array(readif('zero')),np.load(r/'front.npz')['data']))
        rec.update(support_max_deg=peak(np.degrees(front[:,25:27]-start)),support_min_mm=front[:,2:7].min()*1000,
            support_acc_ratio=peak(front[:,29:31]/amax),support_peak_F=max(mag(front[:,31:34])),support_peak_M=max(mag(front[:,34:37])))
        if len(front)>1:
            speed=front[:,27:29]
            accel=np.diff(speed,axis=0)/.00025
            v5=speed[::20]
            bound=np.array(t['robot_limits'])
            lims=readif('limits') or read('../iHEAR-HI3-C2/runs/P00/limits.json')
            rec.update(static_shank_mm=front[:,3].min()*1000,static_sleeve_mm=front[:,4].min()*1000,
                static_speed_ratio=peak(speed/vmax),static_fd_ratio=peak(accel/amax),
                static_jerk025=rms(np.diff(accel,axis=0)/.00025),
                static_jerk5=rms(np.diff(v5,n=2,axis=0)/.005**2) if len(v5)>2 else None,
                static_torque=peak(front[:,7:13]/lims['torque']),static_rv=peak(front[:,19:25]/lims['robotv']))
            rec['static_ok']=int(np.isfinite(front).all() and np.all((front[:,25:27]>=0)&(front[:,25:27]<=np.deg2rad(125)))
                and np.all((front[:,13:19]>=bound[:,0])&(front[:,13:19]<=bound[:,1]))
                and max(rec[k] for k in ['support_acc_ratio','static_speed_ratio','static_fd_ratio','static_torque','static_rv'])<=1
                and rec['support_peak_F']<=200 and rec['support_peak_M']<=60 and rec['support_min_mm']>=0)
    if not readif('handoff'):
        reason=rec['reason']
        stage='TAKEOVER'
        if ' lower ' in reason or 'SHANK_STATE' in reason or 'SUPPORT_CLEARANCE' in reason:stage='GEOMETRY'
        if 'INITIAL' in reason or 'PHYSICAL' in reason or 'CONTACT' in reason:stage='ASSEMBLY'
        return dict(rec,stage=stage),[]
    rec.update(entered=1,stage='OUTBOUND')
    result=readif('D_RESULT')
    if not result:return rec,[]
    good=result['status']=='COMPLETE'
    rec.update(status=result['status'],complete=int(good),task_s=result['task_elapsed_s'])
    if rec['status']=='PREFIX_COMPLETE':rec['reason']='3000 intervals exhausted'
    x=np.load(r/'physical.npy')
    traces=readif('D_TRACE');clocks=rows(r/'clock.csv');cmd=readif('receipts')
    ph=column(clocks,'phase')
    rec.update(stage=ph[-1] if len(ph) else 'OUTBOUND',task_steps=result['steps'])
    # For a rejected interval only score the fully observed 5 ms intervals.
    n=min((len(x)-1)//20,len(traces),len(cmd),len(ph))
    if n<1:return rec,[]
    x=x[:20*n+1]
    truth=x[::20]
    ref=column(traces,'reference_q_rad');est=column(traces,'estimated_state')
    ack=column(cmd,'q_ref_rad')
    w=np.c_[column(traces,'measured_force_n'),column(traces,'measured_moment_nm')]
    cl=column(traces,'clearance_m')
    tau=column(cmd,'command_torque_nm')
    assert np.array_equal(truth[:len(traces),25:29],column(traces,'evaluation_only_human_state')[:n+1])
    if not j['noise_N'] and not j['bias_Fz']:assert peak(truth[:len(w),31:37]-w[:n+1])<1e-7
    assert np.array_equal(x[0,13:],front[-1,13:])
    assert np.array_equal(x[1:,7:13],np.repeat(tau[:n],20,0))
    assert np.array_equal(x[1:,1],np.repeat(np.arange(201,201+n),20))
    assert all(a['applied'] and a['ack_ns']>=a['installed_ns']>=a['permit_ns'] and a['receipt_index']==201+k
        and a['mode']=='TRACK' and a['validation_model_version']=='belief_1' and a['model_version']==1 and
        a['effect_step']==(201+k)*20 and a['native_steps']==20 for k,a in enumerate(cmd[:n]))
    support=readif('support_receipts')
    assert len(support)==202 and np.array_equal(front[1:,7:13],np.repeat(column(support,'command_torque_nm')[:-1],20,0))
    assert all(a['ack_ns']>=a['installed_ns']>=a['permit_ns'] and a['applied'] for a in support[1:])
    assert readif('handoff')['key']==readif('config_ack')['confirmed_key']==readif('core_init')['key']
    assert readif('handoff')['stationary']['stationary_verified'] and readif('handoff')['fast_checks']==201
    core=readif('core');mon=readif('physics');fast=readif('prewrite')
    if good or rec['status']=='PREFIX_COMPLETE':
        proof=readif('physical_proof')
        assert len(traces)==len(clocks)==len(cmd)==n+1 and len(x)==result['steps']+1==20*n+1
        assert proof['verified_native_torque']==20*n and proof['tail_steps']==0 and not proof['limit_violations']
        assert len(fast)==n and all(z['written'] for z in fast)
        assert mon['step_count']['TASK']==20*n and mon['step_count']['STATIC_SUPPORT']==4020
        assert all(sum(mon[key].values())==0 for key in ['shank_bed_contact_steps','rom_violation_steps','missing_interface_load_observation_count'])
        assert mon['step_count']['COMMISSIONING']==mon['step_count']['ACTIVE_RECOVERY']==0
        assert not readif('dynamics')['mismatch'] and readif('transition')['reused']
        assert not sd['secondary'] and not sd['first'] and not sd['unknown'] and sd['revoked']
    rec.update(cpp=core['native'],fallback=core['fallback'],physical_sha=digest(r/'physical.npy'),
        command_sha=hash_array(tau),ref_sha=hash_array(ref),steps_audited=20*n,peak_pred_ratio=peak(column(fast,'predicted_a')/amax),
        plan_count=len(rows(r/'plans.csv')),support_ack=201,task_ack=len(cmd)-1,fast_written=sum(bool(z.get('written')) for z in fast))
    if tag.startswith('P') and (C/('runs/full_'+tag+'/physical.npy')).exists():
        rec.update(C1_equal=int(rec['physical_sha']==digest(C/('runs/full_'+tag+'/physical.npy'))))
    if good:
        assert readif('completion')['commit']['action']=='COMPLETE'
        assert list(dict.fromkeys(ph))==['OUTBOUND','HOLD','RETURN','COMPLETE'] and sum(ph=='HOLD')>=100
    record=Path('records',label,tag+'.npz')
    np.savez_compressed(record,x=truth,phase=ph,ref=ref,est=est,ack=ack,sensed=w,clear=cl,tau=tau,
        permit_ack=np.array([[a.get(k,-1) for k in ('permit_ns','installed_ns','ack_ns','effect_step','native_steps')] for a in cmd],dtype=np.int64))
    assert np.array_equal(np.load(record)['x'],truth)
    parts=[]
    for part in ['TASK','OUTBOUND','HOLD','RETURN']:
        z=np.flatnonzero(ph[:n]==part) if part!='TASK' else np.arange(n)
        if not len(z):continue
        i=z[0];end=z[-1]+1
        assert len(z)==end-i
        m=metrics(tag,part,x[20*i:20*end+1],ref[z],ack[z],w[z],cl[z],t,readif('limits'))
        parts.append(dict(m,full=int(good)))
        if part=='TASK':rec.update({k:v for k,v in m.items() if k not in ['part','from_s']})
        if part=='HOLD':rec.update(hold_error=m['hold_error'],hold_speed=m['hold_speed'])
        if part!='TASK':rec[part+'_s']=m['seconds']
    for part,at,target in [('out',first(ph=='HOLD'),goal),('end',n,start if 'RETURN' in ph else goal)]:
        if at is None or at>=len(est):continue
        rec[part+'_true_deg']=peak(np.degrees(truth[at,25:27]-target))
        rec[part+'_est_deg']=peak(np.degrees(est[at,:2]-target))
        rec[part+'_true_speed']=peak(np.degrees(truth[at,27:29]))
    rec.update(peak_angle_est_deg=peak(np.degrees(est[:n,:2]-truth[:n,25:27])),
        exceeds_10s=int(max(rec.get(k+'_s',0) for k in ('OUTBOUND','RETURN'))>10+1e-8))
    rec['verified_goal']=int(good and rec['out_true_deg']<=1 and rec['out_true_speed']<=2 and rec['hold_error']<=1 and rec['hold_speed']<=2 and rec['end_true_deg']<=1 and rec['end_true_speed']<=2 and rec['physical_ok'] and rec['static_ok'] and not rec['exceeds_10s'])
    return rec,parts

if __name__=='__main__':
    for label in sys.argv[1:]:
        seen=[];phase=[]
        Path('records',label).mkdir(exist_ok=True)
        for name in plan['jobs']:
            if not Path('runs',label,name,'exit').exists():continue
            try:r,ph=capture(name,label)
            except Exception:print('CHECK',label,name,flush=True);raise
            seen.append(r);phase+=ph
            print(label,name,r['status'],r.get('verified_goal'),round(r.get('hold_error',0),4),round(r.get('jerk5',0),2),r.get('reason'))
        if seen:csvsave('tables/'+label+'_runs.csv',seen)
        if phase:csvsave('tables/'+label+'_phases.csv',phase)
