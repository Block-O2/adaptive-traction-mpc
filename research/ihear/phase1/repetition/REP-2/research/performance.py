"""Scientific task metrics. 4 kHz trapezoids share nodes, never intervals."""
from records import *
from collections import Counter
def cost(tag,label,l,r,w):
    F=norm(w[:,:3]);M=norm(w[:,3:6]);T=DT*(r-l)
    assert len(w)==r-l+1 and T>0
    j=np.trapezoid(F,dx=DT);m=np.trapezoid(M,dx=DT)
    return dict(tag=tag,part=label,from_step=l,to_step=r,n=r-l,t0_s=l*DT,t1_s=r*DT,duration_s=T,JF_Ns=j,JM_Nms=m,
        Fpeak_N=F.max(),Mpeak_Nm=M.max(),Fmean_N=j/T,Mmean_Nm=m/T,JF_post_Ns=F[1:].sum()*DT,JM_post_Nms=M[1:].sum()*DT)
def stats(i,z,ref,t,e,d):
    a,h,r,b=d.parts[i-1];name='R'+str(i)
    u=cost(d.tag,name,S+20*a,S+20*b,z[:,31:37])
    tr=np.degrees(z[::20,25:27]-ref[:,:2])[:-1]
    jerk=np.diff(np.degrees(z[:,29:31]),axis=0)/DT
    dt=np.diff(z[::20,0]);vel=z[::20,27:29]
    acc=np.diff(vel,axis=0)/dt[:,None]
    j=np.diff(acc,axis=0)/((dt[:-1]+dt[1:])*.5)[:,None]
    rate=norm(np.diff(z[:,31:34],axis=0))/DT
    tau=z[1:,7:13];fraction=abs(tau)/np.array(d.get('limits')['torque'])
    plans=[v for v in d.plans if a<=int(v['k'])<b]
    active=[v for v in plans if v['kind']!='rest']
    c=d.done[i-1].get('next_k')
    first=d.anchors_for(i)['M']['k']
    u.update(rep=i,task_begin_k=a,task_end_k=b,complete=True,outbound_s=(h-a)*.005,hold_s=(r-h)*.005,return_s=(b-r)*.005,
          hold_credited_s=sum(x['credited_s'] for x in d.get('phase_%02d'%i)['dwell']),
          transition_after_ms=(c-b)*5 if c is not None else None,A_to_M_ms=(first-a)*5,
          gap_min_mm=z[:,2:7].min()*1000,shank_min_mm=z[:,3].min()*1000,sleeve_min_mm=z[:,4].min()*1000,
          cuff_bar_min_mm=z[:,5].min()*1000,cuff_adapter_min_mm=z[:,6].min()*1000,
          measured_sleeve_min_mm=1000*min(v['sleeve_gap_m'] for v in t),torque_peak_fraction=fraction.max(),
          peak_delta_tau_Nm=abs(np.diff(z[:,7:13],axis=0)).max(),F_rate_rms_N_s=rms(rate),F_rate_peak_N_s=rate.max(),
          tracking_vector_rms_deg=norm(rms(tr)),jerk_native_rms_deg_s3=np.sqrt(np.mean(jerk**2)),
          jerk_native_peak_deg_s3=abs(jerk).max(),jerk_200_vector_rms_rad_s3=norm(rms(j)),
          JF_200_left_Ns=norm(z[:-1:20,31:34])@dt,JM_200_left_Nms=norm(z[:-1:20,34:37])@dt,
          calls=b-a,native=b-a,fallback=0,guard_writes=b-a,guard_violations=0,
          peak_effect_age_ms=max((v['k']+1-v['source_plan'])*5 for v in e[:-1]),
          mpc_calls=len(d.calls[i]),mpc_activated=len(active),mpc_positive=sum(int(v['k'])+1<d.parts[-1][-1] for v in active),
          new=sum(v['kind']=='new' for v in plans),inc=sum(v['kind']=='inc' for v in plans),
          rest_activations=sum(v['kind']=='rest' and not v.get('static_bottom') for v in plans),
          bottom_static_activations=sum(bool(v.get('static_bottom')) for v in plans),cpp_hit_rate=1.0,
          prewrite_rejects=0,rom_steps=0,contact_steps=0,load_violations=0,missing_measurement=0,
          invalid_commands=0,protection_interventions=0,ownership_native_steps=(b-a)*20,command_age_faults=0,authority_faults=0)
    for label,arr in [('tracking_deg',tr),('vel_deg_s',np.degrees(z[:,27:29])),('acc_deg_s2',np.degrees(z[:,29:31])),
                      ('jerk_deg_s3',jerk),('vel200_rad_s',vel),('acc200_rad_s2',acc),('jerk200_rad_s3',j)]:
        for ix,key in enumerate(['hip','knee']):
            u[key+'_'+label+'_rms']=rms(arr)[ix];u[key+'_'+label+'_peak']=abs(arr[:,ix]).max()
        u[label+'_vector_rms']=norm(rms(arr));u[label+'_vector_peak']=norm(arr).max()
    for ix,v in enumerate(fraction.max(axis=0),1):u['tau%d_fraction'%ix]=v
    for lab,s,l in [('out',a,h),('hold',h,r),('return',r,b)]:
        part=cost(d.tag,lab,S+20*s,S+20*l,z[(s-a)*20:(l-a)*20+1,31:37])
        for key in ('JF_Ns','JM_Nms'):u[lab+'_'+key]=part[key]
    for key in ('JF_Ns','JM_Nms'):
        assert abs(sum(u[x+'_'+key] for x in ('out','hold','return'))-u[key])<1e-9
    return u

def dist(row,key,vals):
    if not len(vals):return
    for q in (50,90,95,99,100):
        row[key+'_p'+str(q)]=np.percentile(vals,q)
    row[key+'_mean']=np.mean(vals)
def timing(d,name,i,e,solves):
    a=e[0]['k'];b=e[-1]['k']+1;beg=e[0]['begin_ns'];end=e[-1]['frame_end_ns']
    row=dict(part=name,rep=i,k=a,end_k=b,begin_ns=beg,end_ns=end,wall_s=(end-beg)/1e9,intervals=b-a,
             solves=len(solves),wait_frames=sum(bool(x.get('science_wait_start_ns')) for x in e))
    for label,high,low in [('control','candidate_ns','begin_ns'),('cpu','candidate_cpu','thread_start'),
          ('fast','d5_cpu_end','d5_cpu_start'),('pipeline','ack_ns','read_start'),('info','observer_ns','read_start'),
          ('frame','frame_end_ns','read_start'),('handover','handover_end_ns','begin_ns')]:
        vals=[(v[high]-v[low])/1e6 for v in e if v.get(high) and v.get(low)]
        dist(row,label+'_ms',vals)
        if label=='control':row.update(worst_k=a+np.argmax(vals),above_5ms=int(np.sum(np.asarray(vals)>5)))
    dist(row,'mpc_ms',[v['solve_ms'] for v in solves])
    dist(row,'age_ms',[(v['k']+1-v['source_plan'])*5 for v in e])
    for role,times in d.usage.items():
        arr=times[(times[:,0]>=beg)&(times[:,0]<=end),1]/1024
        if len(arr):row[role+'_peak_MiB']=arr.max();row[role+'_end_MiB']=arr[-1]
    bg=d.background
    during=bg[(bg[:,0]>=beg)&(bg[:,0]<=end),1]
    if len(during):row['free_min_MiB']=during.min()/1024
    blocks=[v for v in d.blocks if a<v['k']+v['control']<=b]
    rotate=[v for v in d.archive['rotation'] if a<v['start_k']+v['native']//20<=b]
    row.update(blocks=len(blocks),bytes_enqueued=sum(v['bytes'] for v in blocks),
        writer_elapsed_ms=sum(v['end']-v['start'] for v in blocks)/1e6,writer_cpu_ms=sum(v['cpu_ns'] for v in blocks)/1e6,
        rotate_total_ms=sum(v['ns'] for v in rotate)/1e6,
        written_cumulative_B=sum(v['bytes'] for v in d.blocks if v['end']<=end))
    dist(row,'rotation_us',[v['ns']/1000 for v in rotate])
    for key in ('command_receipts','execution_attempts','causal_sensor_estimates','sensor_samples'):
        # Post-stop blocks can span repetitions. Charge costs by intersected rows.
        total=0
        for r in d.catalog:
            if r['key']!=key:continue
            left=r['first'];right=left+r['n'];start=a+P;stop=b+P
            total+=r['ns']*max(0,min(stop,right)-max(start,left))/r['n']
        row[key+'_post_ms_prorated']=total/1e6
    return row

def collect(d):
    tag=d.tag
    result=read('checks/'+tag+'_continuity.json');assert result['result']=='PASS'
    d.archive=d.get('archive')
    threads=rows(d.p/'threads.csv')
    d.usage={role:np.array([[int(v['mono']),int(v['rss_kib'])] for v in threads if v['role']==role]) for role in ('main','child')}
    d.background=np.array([[int(v['mono']),int(v['free_kib'])] for v in rows(d.p/'background.csv')])
    d.calls={i+1:[] for i in range(len(d.parts))}
    for v in read(d.raw/'planning.json'):
        k=round((v['source_s']-10.24)*200)
        idx=next(i for i,(a,h,t,b) in enumerate(d.parts,1) if a<=k<b)
        d.calls[idx].append(project(v,'solve_ms selected source_s phase request_id'))
    front=np.load(d.p/'front.npz')['data']
    zero=next(d.lists('trace',0,1))
    w=np.vstack([zero['cuff_force_world_n']+zero['cuff_moment_world_nm'],front[:,31:37]])
    costs=[cost(tag,'startup',0,S,w)];reps=[];trans=[];perf=[];windows=[]
    # Separate streaming sum over the original raw block layout.
    total=np.array([costs[0]['JF_Ns'],costs[0]['JM_Nms']]);last=w[-1];peak=np.zeros(2)
    for q in d.blocks:
        with open(d.p/'segments'/q['file'],'rb') as f:x=pickle.load(f)['x']
        w=np.vstack([last,x[:,31:37]]);last=w[-1]
        vals=np.c_[norm(w[:,:3]),norm(w[:,3:])]
        total+=np.trapezoid(vals,dx=DT,axis=0);peak=np.maximum(peak,vals.max(axis=0))
    for i,(a,h,t,b) in enumerate(d.parts,1):
        if i>1:
            k=d.parts[i-2][-1];m=d.anchors_for(i)['M']['k']
            z,q,_,e,_=d.interval(k,m+5)
            stop=(a-k)*20;first=(m-k)*20
            c=cost(tag,'T'+str(i-1),S+20*k,S+20*a,z[:stop+1,31:37])
            costs.append(c.copy())
            jerk=np.diff(np.degrees(z[:,29:31]),axis=0)/DT
            c.update(before=i-1,after=i,T_k=k,A_k=a,M_k=m,T_to_A_ms=(a-k)*5,T_to_M_ms=(m-k)*5,A_to_M_ms=(m-a)*5,
              T_lease_end_k=d.done[i-2]['B'],M_command=P+m,M_first_step=S+20*m+1,
              A_vel_deg_s=norm(np.degrees(z[stop,27:29])),A_acc_deg_s2=norm(np.degrees(z[stop,29:31])),
              peak_jerk_deg_s3=abs(jerk[:stop]).max(),peak_overlap_T_to_M_plus25ms_deg_s3=abs(jerk).max(),
              jerk_at_M_first_deg_s3=abs(jerk[first]).max(),peak_tau_jump_Nm=abs(np.diff(z[:stop+1,7:13],axis=0)).max(),
              A_handover_us=(e[a-k]['handover_end_ns']-e[a-k]['begin_ns'])/1e3,
              gap_min_mm=z[:stop+1,2:7].min()*1000,worker_wait=any(v.get('science_wait_start_ns') for v in e[:m-k+1]),
              complete=True,cpp=a-k,fallback=0)
            for axis,lbl in enumerate(('hip','knee')):
                for off,unit in enumerate(('deg','deg_s','deg_s2')):
                    for event,s in [('T',0),('A',stop),('M',first)]:c[event+'_'+lbl+'_'+unit]=np.degrees(z[s,25+2*off+axis])
            trans.append(c);perf.append(timing(d,c['part'],i-1,e[:a-k],[]))
        z,ref,tr,e,_=d.interval(a,b)
        u=stats(i,z,ref,tr,e,d);reps.append(u);costs.append(cost(tag,u['part'],S+20*a,S+20*b,z[:,31:37]))
        perf.append(timing(d,u['part'],i,e[:-1],d.calls[i]))
    assert all(x['to_step']==y['from_step'] for x,y in zip(costs,costs[1:]))
    count=costs[-1]['to_step'];assert count==result['steps'] and count==sum(r['n'] for r in costs)
    delta=total-np.sum([[v['JF_Ns'],v['JM_Nms']] for v in costs],axis=0)
    assert abs(delta).max()<1e-8
    checked=dict(tag=tag,part='session',from_step=0,to_step=count,n=count,t0_s=0.,t1_s=count*DT,duration_s=count*DT,
              JF_Ns=total[0],JM_Nms=total[1],Fpeak_N=max(peak[0],costs[0]['Fpeak_N']),Mpeak_Nm=max(peak[1],costs[0]['Mpeak_Nm']),
              Fmean_N=total[0]/(count*DT),Mmean_Nm=total[1]/(count*DT))
    save(tag+'_costs',costs+[checked]);save(tag+'_repetitions',reps);save(tag+'_transitions',trans);save(tag+'_timing',perf)
    summary=[]
    for title,group in [('startup',costs[:1]),('R1',reps[:1]),('R2_5',reps[1:5]),('R1_5',reps[:5]),('R6_end',reps[5:]),
            ('R2_end',reps[1:]),('motion',reps),('bridges',trans),('session',[checked])]:
        if not group:continue
        for key in ('duration_s','JF_Ns','JM_Nms','Fmean_N','Fpeak_N','Mmean_Nm','Mpeak_Nm','tracking_vector_rms_deg',
                    'jerk_native_rms_deg_s3','jerk_200_vector_rms_rad_s3','F_rate_peak_N_s','torque_peak_fraction','gap_min_mm'):
            if key not in group[0]:continue
            v=np.array([o[key] for o in group])
            summary.append(dict(group=title,N=len(group),metric=key,sum=v.sum() if key in ('duration_s','JF_Ns','JM_Nms') else '',
                       mean=v.mean(),std_population=v.std(),min=v.min(),max=v.max(),span=np.ptp(v)))
    save(tag+'_aggregates',summary)
    obs=d.get('observer');archive=d.archive;last=d.done[-1]['committed_ns']
    names=[d.p,d.raw]
    timing_all=dict(tag=tag,wall_s=(obs['end']-obs['start'])/1e9,physical_s=count*DT,task_wall_s=(last-perf[0]['begin_ns'])/1e9,
        post_s=(obs['end']-last)/1e9,peak_rss_kib=obs['child_usage']['ru_maxrss'],
        worker_peak_kib=max(d.usage['child'][:,1]),free_min_kib=d.background[:,1].min(),
        archive_bytes=archive['bytes'],queue_high=archive['queue_high'],drain_ms=archive['drain_ns']/1e6,
        runtime_write_s=sum(v['ns'] for v in d.catalog)/1e9,runtime_bytes=sum(v['bytes'] for v in d.catalog),
        disk_bytes=sum(y.stat().st_size for x in names for y in x.rglob('*') if y.is_file()),
        JF_checksum_residual_Ns=delta[0],JM_checksum_residual_Nms=delta[1],step_residual=0)
    if (d.p/'archive_stop.json').exists():
        after=d.get('archive_stop');timing_all['worker_close_s']=(after['end']-after['start'])/1e9
    write('checks/'+tag+'_resources.json',timing_all)
    print(tag,checked,timing_all,flush=True)

if __name__=='__main__':
    for label in sys.argv[1:]:collect(Data(label))
