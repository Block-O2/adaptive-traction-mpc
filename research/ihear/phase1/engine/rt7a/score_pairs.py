"""Common task windows, physical constraints, pairwise changes and exact JF partition."""
from audit import *
lim=read('data/limits.json')['limits']
def peak(x):return float(np.max(np.abs(x)))
def norm(x):return np.linalg.norm(x,axis=-1)
def rms(x):return np.sqrt(np.mean(norm(x)**2))
def angles(q):return np.rad2deg(q)
def measure(p,a):
    d=directory(p,a);r=directory(p,'RT7a')
    v=read(r/'evaluation.json');limits=read(r/'limits.json')
    z=dict(np.load(file(p,a)));g=truth[p]
    stage=z['stage'];assert stage[-1]=='COMPLETE'
    b=int(np.flatnonzero(stage=='OUTBOUND')[0]);q=z['qpos'];dq=z['qvel'];u=z['ctrl']
    monitor=read('replay/'+p+'_B16_monitor.json') if a=='B16' else read(d/'physics.json')
    time=z['time_s'];t=z['measurement_s']
    assert np.array_equal(time[::20],t) and np.allclose(np.diff(time),.00025,atol=1e-10,rtol=0)
    assert np.isfinite(np.column_stack([q,dq])).all()
    F=norm(z['wrench'][:,:3]);M=norm(z['wrench'][:,3:])
    e=angles(q[::20,:2]-z['reference'][:,:2])
    knee=g['hip_xz_m'][1] + g['thigh_length_m']*np.sin(q[:,0])
    sh=q[:,0]-q[:,1]
    gap=(knee+np.minimum(0.,g['shank_length_m']*np.sin(sh))-.045-.012)*1000
    sleeve=(knee+g['sleeve_center_m']*np.sin(sh)-.04*abs(np.sin(sh))-.058*abs(np.cos(sh))-.012)*1000
    if a=='RT7a':
        np.testing.assert_allclose(sleeve[::20],z['sleeve_m']*1000,atol=1e-6,rtol=0)
    bound=np.array(v['robot_limits'])
    entry=dict(person=p,arm=a,prep_s=t[b],entry_step=20*b,F_N=F[b],M_Nm=M[b],shank_mm=gap[20*b],sleeve_mm=sleeve[20*b])
    for k,x in [('hip_deg',angles(q[b*20,0])),('knee_deg',angles(q[b*20,1])),('hip_deg_s',angles(dq[b*20,0])),('knee_deg_s',angles(dq[b*20,1]))]:
        entry[k]=x
    for k,y in [('estimated_deg',angles(z['estimated'][b,:2])),('estimated_deg_s',angles(z['estimated'][b,2:4])),
        ('robot_rad',q[b*20,2:]),('robot_rad_s',dq[b*20,2:]),('applied_Nm',u[b*20]),('cuff_wrench',z['wrench'][b])]:
        entry.update({k+str(i+1):s for i,s in enumerate(y)})
    parts=[]
    for part in list(dict.fromkeys(stage[:-1]))+['TASK','SESSION']:
        if part=='TASK':i,j=b,len(t)-1
        elif part=='SESSION':i,j=0,len(t)-1
        else:
            ix=np.flatnonzero(stage[:-1]==part)
            i,j=ix[0],ix[-1]+1
            assert len(ix)==j-i
        lo=20*i;hi=20*j;cut=slice(lo,hi+1);sl=slice(i,j)
        pos=q[cut];vel=dq[cut];dt=np.diff(t[i:j+1]);T=dt.sum()
        acc=np.diff(vel[:,:2],axis=0)/np.diff(time[cut])[:,None]
        a5=np.diff(vel[::20,:2],axis=0)/dt[:,None]
        jerk5=np.diff(a5,axis=0)/((dt[:-1]+dt[1:])*.5)[:,None]
        jerk025=np.diff(acc,axis=0)/.00025
        f=F[sl]@dt;m=M[sl]@dt
        out=dict(person=p,arm=a,phase=part,start_s=t[i],end_s=t[j],duration_s=T,steps=hi-lo,JF_Ns=f,mean_F_N=f/T,peak_F_N=max(F[sl]),
           JM_Nms=m,mean_M_Nm=m/T,peak_M_Nm=max(M[sl]),tracking_deg=rms(e[sl]),hip_RMS_deg=rms(e[sl,:1]),knee_RMS_deg=rms(e[sl,1:]),
           jerk5=rms(jerk5),jerk025=rms(jerk025),peak_jerk5=max(norm(jerk5)),peak_jerk025=max(norm(jerk025)),
           shank_mm=min(gap[cut]),sleeve_mm=min(sleeve[cut]),min_deg=angles(pos[:,:2]).min(),max_deg=angles(pos[:,:2]).max(),
           v_fraction=peak(vel[:,:2]/lim['task_joint_velocity_limit_rad_s']),a_fraction=peak(acc/lim['task_joint_acceleration_limit_rad_s2']),
           v_over=np.sum(np.any(abs(vel[1:,:2])>lim['task_joint_velocity_limit_rad_s'],axis=1)),
           a_over=np.sum(np.any(abs(acc)>lim['task_joint_acceleration_limit_rad_s2'],axis=1)),
           tau_fraction=peak(u[lo:hi]/limits['torque']),robot_v_fraction=peak(vel[:,2:]/limits['robotv']),
           robot_out=np.sum(np.any((pos[:,2:]<bound[:,0]) | (pos[:,2:]>bound[:,1]),axis=1)))
        if part in monitor['step_count']:
            for col,key in [('native_peak_F_N','maximum_interface_force_n'),('native_peak_M_Nm','maximum_interface_moment_nm'),
                ('shank_contact','shank_bed_contact_steps'),('rom_out','rom_violation_steps'),('missing_wrench','missing_interface_load_observation_count')]:
                out[col]=monitor[key][part]
            assert monitor['step_count'][part]==hi-lo
            if part=='TASK':assert abs(out['shank_mm']-monitor['minimum_clearance_m'][part]*1e3)<1e-5
        if part=='TASK':
            target=np.array([120.,120.])
            h0,h1=20*np.flatnonzero(stage=='HOLD')[0],20*np.flatnonzero(stage=='RETURN')[0]
            out.update(out_s=t[h0//20]-t[b],hold_s=t[h1//20]-t[h0//20],return_s=t[-1]-t[h1//20],
                out_err_deg=peak(angles(q[h0,:2])-target),out_speed_deg_s=peak(angles(dq[h0,:2])),
                hold_err_deg=peak(angles(q[h0:h1+1,:2])-target),hold_speed_deg_s=peak(angles(dq[h0:h1+1,:2])),
                end_err_deg=peak(angles(q[-1,:2])-[5,10]),end_speed_deg_s=peak(angles(dq[-1,:2])),
                end_hip_deg=angles(q[-1,0]),end_knee_deg=angles(q[-1,1]),end_hip_deg_s=angles(dq[-1,0]),end_knee_deg_s=angles(dq[-1,1]))
            out['goal_ok']=int(all(out[k+'_err_deg']<=1 and out[k+'_speed_deg_s']<=2 for k in ['out','hold','end'])
                and max(out['out_s'],out['return_s'])<=10 and out['hold_s']>=.5-1e-9)
            out['physical_ok']=int(min(out['shank_mm'],out['sleeve_mm'],out['min_deg'])>=0 and out['max_deg']<=125
                and max(out[k] for k in ('v_fraction','a_fraction','tau_fraction','robot_v_fraction'))<=1
                and not sum(out[k] for k in ('robot_out','shank_contact','missing_wrench','rom_out')) and out['native_peak_F_N']<=200 and out['native_peak_M_Nm']<=60)
            if a=='B16':
                old=read('scores/'+d.name+'.json')['phases']['TASK']
                np.testing.assert_allclose([T,f,m,out['tracking_deg'],out['jerk5']],[old['time'],old['jf'],old['jm'],norm(old['track']),norm(old['j'])],rtol=1e-10)
        parts.append(out)
    return entry,parts
def build():
    tasks=[];stages=[];entries=[];diff=[];summ=[];pairs=[];split=[]
    for p in PEOPLE:
        for a in ARMS:
            ent,rows_=measure(p,a)
            task=next(o for o in rows_ if o['phase']=='TASK')
            tasks.append(task);stages.extend(rows_);entries.append(ent)
            print(p,a,'task',*[round(task[k],4) for k in ['duration_s','JF_Ns','mean_F_N','tracking_deg','jerk5','jerk025','end_err_deg','end_speed_deg_s','goal_ok','physical_ok']])
        b,r=entries[-2:]
        diff.append(dict(person=p,**{k:r[k]-b[k] for k in b if k not in ('person','arm')}))
        b,r=tasks[-2:]
        x=(b['duration_s']-r['duration_s'])*(b['mean_F_N']+r['mean_F_N'])/2
        y=(b['mean_F_N']-r['mean_F_N'])*(b['duration_s']+r['duration_s'])/2
        assert abs(x+y-b['JF_Ns']+r['JF_Ns'])<1e-8
        split.append(dict(person=p,saved_Ns=x+y,time_Ns=x,mean_force_Ns=y,time_pct=100*x/(x+y),mean_force_pct=100*y/(x+y)))
    for k in list(tasks[0])[3:]:
        B=np.array([r[k] for r in tasks[::2]],float);R=np.array([r[k] for r in tasks[1::2]],float)
        for p,x,y in zip(PEOPLE+['Mean'],list(B)+[B.mean()],list(R)+[R.mean()]):
            obj=dict(person=p,metric=k,B16=x,RT7a=y,delta=y-x,change_pct=100*(y/x-1) if x else None)
            pairs.append(obj)
            if p=='Mean':summ.append(dict(obj,lower=int(sum(R<B)),equal=int(sum(R==B)),higher=int(sum(R>B)),
                            mean_of_pair_pct=np.mean(100*(R/B-1)) if np.all(B!=0) else None))
    tot={k:np.mean([r[k] for r in split]) for k in ['saved_Ns','time_Ns','mean_force_Ns']}
    split.append(dict(person='Mean',**tot,time_pct=100*tot['time_Ns']/tot['saved_Ns'],mean_force_pct=100*tot['mean_force_Ns']/tot['saved_Ns']))
    for name,v in [('task',tasks),('phases',stages),('entry',entries),('entry_delta',diff),('paired',pairs),('summary',summ),('force_split',split)]:table(name,v)
    print(split[-1])
if __name__=='__main__':build()
