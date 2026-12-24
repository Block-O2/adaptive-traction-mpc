"""Pair command and response with the ACK index, not with the time it was computed."""
from capture import *
from dataclasses import asdict
sys.path.insert(0,'shadow')
from mechanics import design,torque,H0,B0,DT
from qp import Config
from observer import Observer
T=Path('tables')
C2=Path('../iHEAR-HI3-C2')
def sensor_static(u):
    y=u['sample']
    assert y['arrival_time_s']==y['sample_time_s']==0 and y['new_sample']
    x=np.concatenate([np.ravel(y[k]) for k in ('attachment_position_m','attachment_rotation_matrix',
        'attachment_angular_velocity_rad_s','attachment_velocity_m_s','cuff_force_vector_n','cuff_moment_vector_nm')])
    p=Observer().push(x[:18],x[18:])[:2]
    angle=start[0]-start[1]
    A=np.array([[np.cos(start[0]),np.cos(angle)],[np.sin(start[0]),np.sin(angle)]])
    r=A@H0[2:]
    l=r@(p-H0[:2])/(r@r)
    d=p-H0[:2]-l*r
    # Independent computation in actual length units.
    H=np.r_[H0[:2]+d*min(1.,.00025/max(1e-15,mag(d))),np.zeros(2)]
    H[2:]=np.linalg.solve(A,p-H[:2])
    tau=torque(start[None],x[None,18:],H)[0]
    b=B0.copy()
    b[3:5]*=H[2:]/H0[2:]
    base=design(start[None],np.zeros((1,2)),np.zeros((1,2)))[0]@b
    mu=tau@base/(base@base)
    b[:2]*=mu*l*l
    dual=np.r_[sum(tau),-tau[1]]/A[0]
    b[3:5]=.75*dual+.25*mu*b[3:5]
    b[2]=H[2]*b[4]/9.81
    fit=u['model']
    dh=peak(H-modelH(fit));db=peak(b-fit['beta'])
    assert dh<1e-9 and db<1e-9
    return dict(check_H_m=dh,check_beta=db,mount_x_mm=1000*H[0],mount_z_mm=1000*(H[1]-H0[1]),
        dual1=dual[0],dual2=dual[1],g1=b[3],g2=b[4],min_eigen=u['calculation']['min_eigen'],
        local_nm=mag(u['calculation']['carry_nm']))

def load_grid():
    rng=np.random.default_rng(590463)
    hip=rng.uniform(15,108,3072)
    q=np.deg2rad(np.c_[hip,np.clip(hip+rng.uniform(-33,24,len(hip)),8,116)])
    Y=design(q,rng.uniform(-.7,.7,q.shape),rng.uniform(-1.35,1.35,q.shape))
    return Y
GRID=load_grid()
def grid(beta):
    return rms(GRID@beta)

def ids(d,z):
    r=read(d/'shadow/events.json')
    tap=read(d/'tap.json')
    a=np.load(d/'shadow/stream.npz')
    s=a['samples'];ns=a['ns'];active=a['active']
    assert not tap['error'] and not tap['exit'] and tap['sent']==r['frames']==len(active)==len(s)==len(z['x'])
    assert r['cfg']==asdict(Config()) and not r['blocked'] and not r['errors']
    np.testing.assert_array_equal(s[:,0],np.arange(len(s)))
    np.testing.assert_allclose(s[:,1],z['x'][:,0],atol=1e-9,rtol=0)
    np.testing.assert_array_equal(s[:,21:],z['sensed'])
    np.testing.assert_allclose(active[0],np.r_[-1,H0,B0,np.zeros(6)],atol=1e-13,rtol=0)
    t=read(d/'evaluation.json')
    truth=np.array(t['beta']);m=read(d/'static.json')['model']
    idx=np.r_[0,np.flatnonzero(np.diff(active[:,0]))+1]
    assert list(idx[1:])==[x[0] for x in r['versions'][1:]]
    errs=[grid(row[5:16]-truth) for row in active[idx]]
    return dict(frames=len(s),solves=r['solves'],accepted=len(idx)-1,errors=r['errors'],
        harmful=int(sum(np.diff(errs)>.01)),first_update_s=idx[1]*DT if len(idx)>1 else None,
        grid_prior=errs[0],grid_session=grid(np.array(m['beta'])-truth),grid_end=errs[-1],
        geom_end_mm=1000*mag(active[-1,1:5]-t['H']),
        id_ms50=np.median(ns[:,1])/1e6,id_ms99=np.percentile(ns[:,1],99)/1e6,id_cpu_sum_ms=ns[:,2].sum()/1e6,
        id_send_us99=np.percentile(tap['ns'],99)/1e3)
def measurement_windows(x,tau,ref):
    # n intervals [0,n*dt]. Include central differences through n*dt
    # whenever the next sample exists, including t=5ms.
    v=x[:,27:29]
    jf=mag(x[:-1,31:34]);jm=mag(x[:-1,34:37])
    e=np.degrees(x[:-1,25:27]-ref[:-1])
    a=np.diff(v,axis=0)/DT
    j=np.diff(a,axis=0)/DT
    energy=mag(j)**2
    du=np.diff(tau,axis=0)
    assert peak(np.diff(x[:,0])-DT)<1e-8 and len(x)==len(tau)
    info=dict(task_step=mag(du[0]),task_abs_axis=peak(du[0]),task_cmdpeak=max(mag(du)),
              task_peak_ms=(1+np.argmax(energy))*5,task_j=rms(j),task_JF=sum(jf)*DT,task_JM=sum(jm)*DT,
              task_track=rms(e),jerk5ms=mag(j[0]),jerk10ms=mag(j[1]),actual_a_0_5=mag(a[0]),
              actual_a_5_10=mag(a[1]),actual_dw5=mag(x[1,31:34]-x[0,31:34]),
              actual_dw10=mag(x[2,31:34]-x[1,31:34]))
    for ms in (50,500):
        n=ms//5
        for k,val in dict(j=rms(j[:n]),peak=max(mag(j[:n])),energy_pct=100*sum(energy[:n])/sum(energy),
                accel=max(mag(a[:n])),JF=sum(jf[:n])*DT,JM=sum(jm[:n])*DT,
                Fmax=max(jf[:n+1]),Mmax=max(jm[:n+1]),track=rms(e[:n]),step_peak=max(mag(du[:n])),
                end_sleeve=x[n,4]*1000,min_sleeve=min(x[:n+1,4])*1000,
                lift_mm=(x[n,4]-x[0,4])*1000,ref_deg=peak(np.degrees(ref[:n+1]-ref[0]))).items():
            info[k+str(ms)]=val
    return info
def host_cost(d,elapsed):
    a,b=map(lambda x:read(d/(x+'.json')),['host','end_host'])
    out=dict(host_s=(b['time_ns']-a['time_ns'])*1e-9,thread_cpu_s=(b['cpu']-a['cpu'])*1e-9,
             host_load1=float(a['load'].split()[0]))
    if elapsed:out['cpu_ms_per_sim_s']=out['thread_cpu_s']*1000/(elapsed+1.005)
    if (d/'latency.csv').exists():
        records=rows(d/'latency.csv')
        assert len(records)==round(elapsed/.005)+1 and not records[-1]['d5_cpu_end']
        records=records[:-1]  # terminal sample with no subsequent command
        def col(name):return np.array([float(y[name]) for y in records])
        measures=dict(frame_cpu=col('cpu_until_frame_end')/1e6,d5_cpu=(col('d5_cpu_end')-col('d5_cpu_start'))/1e6,
            wall=(col('frame_end_ns')-col('begin_ns'))/1e6,
            solve=np.array([float(y['solve_ms']) for y in rows(d/'plans.csv') if y['solve_ms']]))
        for key,x in measures.items():
            for token,val in [('mean',np.mean(x)),('p50',np.median(x)),('p99',np.percentile(x,99)),('max',max(x))]:
                out[key+'_'+token+'_ms']=val
    return out

def support(d):
    if not (d/'edge_checks.json').exists():return {}
    checks=read(d/'edge_checks.json')
    if not checks:return {}
    first=checks[0]['check']
    u0=np.array(read(d/'assembly.json')['torque'])
    info=dict(static_proposed=mag(np.array(first['torque'])-u0),static_first_fast=checks[0]['decision'])
    f=d/'support_receipts.json'
    if not f.exists():f=d/'partial_support.json'
    if f.exists():
        a=read(f)
        info.update(static_receipts=len(a)-1)
        if len(a)>1:
            assert checks[0]['decision']=='ELIGIBLE'
            assert np.array_equal(first['torque'],a[1]['command_torque_nm'])
            info.update(static_step=mag(np.array(a[1]['command_torque_nm'])-u0),
                static_Fstep=mag(np.diff(column(a[:2],'selected_command_force_total_n'),axis=0)[0]),
                static_Mstep=mag(np.diff(column(a[:2],'selected_command_moment_total_nm'),axis=0)[0]),
                static_max_step=max(mag(np.diff(column(a,'command_torque_nm'),axis=0))))
    return info
def motion(d,z):
    info=measurement_windows(z['x'],z['tau'],z['ref'])
    if (d/'front.npz').exists():
        x=np.load(d/'front.npz')['data'][19::20]
        allx=np.vstack((read(d/'zero.json'),x[:-1],z['x']))
        j=np.diff(allx[:,27:29],n=2,axis=0)/DT**2
        assert np.array_equal(x[-1,13:],z['x'][0,13:])
        info.update(session_jerk=rms(j),seam_jerk=mag(j[len(x)-1]),session_peak=max(mag(j)),
            static_jerk_peak=max(mag(j[:len(x)-1])),session_sleeve_mm=min(allx[:,4])*1000)
    if (d/'receipts.json').exists():
        a=read(d/'receipts.json')
        assert a[0]['receipt_index']==201 and a[1]['receipt_index']==202
        w=column(a,'selected_command_force_total_n');m=column(a,'selected_command_moment_total_nm')
        for k in [0,1]:
            for name,y in [('force',w),('moment',m)]:
                info[f'cmd_{name}_{k}']=mag(y[k])
        info.update(cmd_Fstep=mag(w[1]-w[0]),cmd_Mstep=mag(m[1]-m[0]))
        info.update(task_source_ms=1e3*(a[1]['source_sample_time_s']-a[0]['start_physics_s']),
                    task_apply_ms=1e3*(a[1]['start_physics_s']-a[0]['start_physics_s']))
        info['task_pred0']=mag(read(d/'prewrite.json')[0]['predicted_a'])
    if (d/'launch.json').exists():
        u=read(d/'launch.json')
        cf=column(u,'cf');p=column(u,'post')
        # Independently test the original near-bed inequality on post-filter values.
        opt=read(d/'options.json')
        T=opt['clearance_response_s'];g=opt['clearance_adverse_acceleration_m_s2']
        assert T==.08 and g==1.5
        req=2*(1e-5-cf[:,0]-T*cf[:,1])/T**2+g
        margin=(np.sum(cf[:,2:4]*p,axis=1)+cf[:,4]-req)
        assert peak(req-cf[:,5])<1e-9
        info.update(cf_margin_min=min(margin),cf_neg=int(sum(margin < -1e-8)),cf_count=int(sum(cf[:100,6])),
            cf_required0=req[0],cf_actual0=req[0]+margin[0],cf_raw0=mag(u[0]['raw']),
            cf_dNm0=mag(u[0]['correction']),cf_gap0=1000*cf[0,0],pd0=mag(u[0]['pd']),
            ref_first_derivative_ms=5*next(i for i,q in enumerate(column(u,'ref')) if peak(q[1:])>1e-10))
    return info

def collect(label,records):
    out=[]
    for r in records:
        name=r['run']
        if name not in plan['jobs']:continue
        d=C2/'runs'/name if label=='C2' else Path('runs',label,name)
        meta=dict(label=label,run=name,group=r['group'],person=r['person'],stage=r['stage'],status=r['status'])
        if (d/'static.json').exists() and read(d/'static.json')['calculation']['arm']=='split':
            meta.update(sensor_static(read(d/'static.json')))
        meta.update(support(d))
        if (d/'end_host.json').exists():meta.update(host_cost(d,float(r.get('task_s') or 0)))
        if r.get('seconds'):
            f=C2/'records'/(name+'.npz') if label=='C2' else Path('records',label,name+'.npz')
            with np.load(f) as z:
                meta.update(motion(d,z))
                assert abs(meta['task_j']-float(r['jerk5']))<1e-6
                assert abs(meta['task_JF']-float(r['JF']))<1e-6 and abs(meta['task_JM']-float(r['JM']))<1e-6
                assert abs(meta['task_track']-float(r['tracking']))<1e-8
                if plan['jobs'][name]['tap']=='on':meta.update(ids(d,z))
        out.append(meta)
    return out
if __name__=='__main__':
    for label in sys.argv[1:]:
        rs=rows(C2/'tables/runs.csv' if label=='C2' else T/(label+'_runs.csv'))
        summary=collect(label,rs)
        csvsave(T/(label+'_startup.csv'),summary)
        print(label,len(summary),sum(int(x.get('cf_neg',0)) for x in summary),'clearance shortfalls')
