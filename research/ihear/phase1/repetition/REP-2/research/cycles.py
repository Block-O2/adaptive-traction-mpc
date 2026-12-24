"""Cycle comparisons on physical nodes. Metadata is checked, never put into a state norm."""
from records import *
from itertools import combinations
from types import SimpleNamespace
PHASE=['OUTBOUND','HOLD','RETURN']
SIGNALS={'q_deg':(25,27),'dq_deg_s':(27,29),'ddq_deg_s2':(29,31),'force_N':(31,34),
    'moment_Nm':(34,37),'tau_Nm':(7,13),'robot_rad':(13,19),'robot_rad_s':(19,25)}
def cycle(d,i):
    a,h,t,b=d.parts[i-1];s=d.anchors_for(i)
    z,q,tr,e,_=d.interval(a,b)
    # Left endpoint is the last completed startup step (predecessor).
    # The special legacy origin_node already displays the newly armed torque.
    if a==0:z[0]=np.load(d.p/'front.npz')['data'][-1]
    cmd=list(d.lists('command_receipts',P+a,P+b+1))
    ref=np.array([v['q_ref_rad']+v['dq_ref_rad_s'] for v in cmd])
    # Keep values in the recorded units until after subtraction.
    fields={k:z[:,l:r] for k,(l,r) in SIGNALS.items()}
    fields.update(Fnorm_N=norm(z[:,31:34])[:,None],Mnorm_Nm=norm(z[:,34:37])[:,None])
    control={name:q[:,2*j:2*j+2] for j,name in enumerate(('qref_deg','dqref_deg_s','ddqref_deg_s2'))}
    control.update(tracking_deg=z[::20,25:27]-q[:,:2],applied_ref_deg=ref[:,:2],
         applied_dref_deg_s=ref[:,2:4],
         observed_force_N=np.array([r['measured_force_n'] for r in tr]),
         observed_moment_Nm=np.array([r['measured_moment_nm'] for r in tr]))
    boundaries=[]
    for event,snap in s.items():
        k=snap['k'];l=k-a;v=z[l*20]
        assert snap['time_s']==v[0] and snap['command']==P+k and snap['model']==351 and snap['mode']=='TRACK'
        current=cmd[l];pre=cmd[l-1] if l else next(d.lists('command_receipts',P+a-1,P+a))
        assert current['effect_step']==S+k*20 and np.array_equal(pre['command_torque_nm'],v[7:13])
        if current['native_steps']:
            nextz=z[l*20+1] if k<b else d.interval(k,k+1)[0][1]
            assert np.array_equal(current['command_torque_nm'],nextz[7:13])
        state={k:v[l*20] for k,v in fields.items()}
        state.update({k:v[l] for k,v in control.items()})
        state.update(observer_deg=snap['q'][:2],observer_deg_s=snap['q'][2:],
           fast_deg_s2=snap['fast'],slow_deg_s2=snap['slow'],
           ack_torque_Nm=current['command_torque_nm'],ref_history_deg=[x[1] for x in snap['ref']],
           ref_history_deg_s=[x[2] for x in snap['ref']],response_N=[v['force'] for v in snap['response']],
           response_Nm=[v['moment'] for v in snap['response']],response_point_m=[v['point'] for v in snap['response']],
           remaining_ms=[(snap['end']-S-20*k)*.25],source_age_ms=[(k-snap['plan_source'])*5])
        for key in ('interface_translation_human_m','interface_velocity_human_m_s','interface_rotation_human_rad',
                    'interface_angular_velocity_human_rad_s','robot_joint_torque_slew_nm_s'):
            state[key]=snap['monitor'][key]
        for key in ('attachment_position_m','attachment_rotation_matrix','attachment_velocity_m_s','attachment_angular_velocity_rad_s'):
            state[key]=snap['measurement'][key]
        for key in ('cuff_wrench_world','cuff_wrench_slew_world_per_s','command_wrench_world','command_wrench_slew_world_per_s'):
            u=snap['monitor'][key];state[key+'_N']=u[:3];state[key+'_Nm']=u[3:]
        state={k:np.asarray(v,float).ravel() for k,v in state.items()}
        meta=dict(rep=i,event=event,k=k,step=S+k*20,t_s=v[0],parent_id=P+k-1,ack_id=P+k,ack_native_steps=current['native_steps'],
             ack_source_step=current['source_step'],ack_lease=current.get('lease_id'),phase=snap['phase'],plan=snap['plan'],
             plan_source=snap['plan_source'],lease_end=snap['end'],model=snap['model'],mode=snap['mode'],capture=snap['source'],
             pending_after_ACK=0,final_unused=not current['native_steps'],
             ref_window=len(snap['ref']),response_window=len(snap['response']),
             delivered=snap['signals']['measurement_layer']['_delivered_index'],ref_min_time=snap['ref'][0][0],
             last_response_id=snap['response'][-1]['receipt_index'])
        assert meta['delivered']==P+k and meta['last_response_id'] in (P+k-1,P+k)
        boundaries.append((meta,state))
    return SimpleNamespace(i=i,k=a,fields=fields,control=control,bounds=boundaries,
        cuts=(np.array([a,h,t,b])-a)*20,m=(s['M']['k']-a)*20,phase=PHASE,JF=np.trapezoid(fields['Fnorm_N'][:,0],dx=DT),
        JM=np.trapezoid(fields['Mnorm_Nm'][:,0],dx=DT))
def units(k,x):return np.degrees(x) if '_deg' in k else x
def flat(values):
    return {k+'_'+str(j+1):float(u) for k,v in values.items() for j,u in enumerate(units(k,v))}
def distances(a,b):
    for (m,x),(n,y) in zip(a.bounds,b.bounds):
        assert m['event']==n['event']
        z=dict(earlier=a.i,later=b.i,event=m['event'],lag=b.i-a.i)
        for k,v in x.items():
            assert v.shape==y[k].shape
            diff=units(k,y[k]-v)
            z[k]=abs(diff).max()
            if k in ('force_N','moment_Nm','tau_Nm'):z[k+'_L2']=norm(diff)
        yield z

def relative(a,b,event):
    sa=a.m if event=='M' else a.cuts[-1] if event=='T' else 0
    sb=b.m if event=='M' else b.cuts[-1] if event=='T' else 0
    lo=max(-sa,-sb);hi=min(a.cuts[-1]-sa,b.cuts[-1]-sb)
    return sa+lo,sb+lo,hi-lo,lo
def diffs(a,b,la,lb,n,what='physical'):
    src='fields' if what=='physical' else 'control'
    step=1 if src=='fields' else 20
    assert not any(x%step for x in (la,lb,n))
    for key,v in getattr(a,src).items():
        yield key,units(key,getattr(b,src)[key][lb//step:(lb+n)//step+1]-v[la//step:(la+n)//step+1])
def value(delta,key):
    if key=='tau_Nm':return abs(delta).max(axis=1)
    return norm(delta)
def first(v):
    wh=np.flatnonzero(v)
    return int(wh[0]) if len(wh) else None
def summarize(delta,coord,start,**metadata):
    key=metadata['signal'];dif=abs(delta).max(axis=1);vec=norm(delta)
    j=first(dif);r=first(dif>1e-8)
    return dict(**metadata,samples=len(dif),duration_earlier_s=coord[-1]-coord[0],
           max_abs=abs(delta).max(),max_L2=vec.max(),rms_components=np.sqrt(np.mean(delta**2)),
           rms_vector=rms(vec),integral_L2_s=np.trapezoid(vec,x=coord),
           integral_L1_s=np.trapezoid(abs(delta).sum(axis=1),x=coord),
           integral_signed_s=np.trapezoid(delta[:,0],x=coord) if delta.shape[1]==1 else None,
           first_sample=j,first_from_A_s=coord[j]+start if j is not None else None,
           first_gt_1e8neg_from_A_s=coord[r]+start if r is not None else None,peak_from_A_s=coord[dif.argmax()]+start)
def slices(a,b):
    for label in ('A','M','T'):
        l,r,n,offset=relative(a,b,label)
        yield 'event_'+label,l,r,n,offset
    for phase,x,y,n,m in zip(PHASE,a.cuts,b.cuts,np.diff(a.cuts),np.diff(b.cuts)):
        yield phase,x,y,min(n,m),0
def direct(a,b,label,l,r,n,offset):
    for source,step in [('physical',1),('control',20)]:
        coord=np.arange(n//step+1)*step*DT
        for key,delta in diffs(a,b,l,r,n,source):
            yield summarize(delta,coord,l*DT,earlier=a.i,later=b.i,alignment=label,signal=key,offset_s=offset*DT,
                first_left_step=S+20*a.k+l,first_right_step=S+20*b.k+r,dt_ms=step*.25)
def progress(cycle,p):
    l,r=cycle.cuts[p:p+2]
    if p==1:return np.linspace(0,1,r-l+1)
    x=cycle.fields['q_deg'][l:r+1]
    s=np.r_[0.,np.cumsum(norm(np.diff(x,axis=0)))]
    assert (np.diff(s)>0).all()
    return s/s[-1]
def normalized(a,b,p):
    # Evaluate the later trajectory on the earlier observed progress grid.
    # Integrals retain seconds of the earlier phase. They are not actual cost changes.
    u=progress(a,p);v=progress(b,p)
    la,ea=a.cuts[p:p+2];lb,eb=b.cuts[p:p+2]
    for source,step in [('fields',1),('control',20)]:
        coord=np.arange(len(u[::step]))*step*DT
        for key,data in getattr(a,source).items():
            left=data[la//step:ea//step+1];right=getattr(b,source)[key][lb//step:eb//step+1]
            y=np.column_stack([np.interp(u[::step],v[::step],r) for r in right.T])
            yield summarize(units(key,y-left),coord,la*DT,earlier=a.i,later=b.i,alignment='progress_'+PHASE[p],signal=key,
                first_left_step=S+20*a.k+la,first_right_step=S+20*b.k+lb,offset_s=0,dt_ms=step*.25)

def survey(a,b):
    N=min(a.cuts[-1],b.cuts[-1])+1
    row=dict(earlier=a.i,later=b.i,lag=b.i-a.i,duration_delta_ms=(b.cuts[-1]-a.cuts[-1])*.25,
          delta_JF_Ns=b.JF-a.JF,delta_JM_Nms=b.JM-a.JM,common_A_s=(N-1)*DT)
    for key in ('q_deg','dq_deg_s','ddq_deg_s2','tau_Nm','force_N','moment_Nm','Fnorm_N'):
        x=a.fields[key];y=b.fields[key]
        d=units(key,y[:N]-x[:N])
        row['A_'+key]=abs(d).max()
        if key=='Fnorm_N':
            g=d[:,0]
            row['A_signed_Ns']=np.trapezoid(g,dx=DT)
            row['A_DF_Ns']=np.trapezoid(abs(g),dx=DT)
            row['A_tail_net_Ns']=np.trapezoid(y[N-1:,0],dx=DT)-np.trapezoid(x[N-1:,0],dx=DT)
        if key=='force_N':row['A_Dvec_Ns']=np.trapezoid(norm(d),dx=DT)
        phase=[];vec=0.;ab=0.;sg=0.
        for l,r,n,m in zip(a.cuts,b.cuts,np.diff(a.cuts),np.diff(b.cuts)):
            stop=min(n,m)+1
            sub=units(key,y[r:r+stop]-x[l:l+stop])
            phase.append(abs(sub).max())
            if key=='Fnorm_N':
                sg+=np.trapezoid(sub[:,0],dx=DT);ab+=np.trapezoid(abs(sub[:,0]),dx=DT)
            if key=='force_N':vec+=np.trapezoid(norm(sub),dx=DT)
        row['phase_'+key]=max(phase)
        if key=='Fnorm_N':
            row.update(phase_signed_Ns=sg,phase_DF_Ns=ab,unpaired_net_Ns=row['delta_JF_Ns']-sg)
            # Positive-area tail costs for the non-shared part of each phase.
            tail=sum(np.trapezoid(z.fields[key][start+min(xlen,ylen):start+length+1,0],dx=DT)
                     for z in (a,b) for start,length,xlen,ylen in zip(z.cuts,np.diff(z.cuts),np.diff(a.cuts),np.diff(b.cuts)))
            row.update(unpaired_JF_Ns=tail,phase_DF_including_tails_Ns=ab+tail)
        if key=='force_N':row['phase_Dvec_Ns']=vec
    assert abs(row['A_signed_Ns']+row['A_tail_net_Ns']-row['delta_JF_Ns'])<1e-9
    return row

def fade(a,b,table,hits):
    assert (a.cuts==b.cuts).all()
    _,h,t,n=a.cuts
    windows=[('out_0_0.5',0,2000),('out_0_1',0,4000),('out_0_2',0,8000),('out_after2',8000,h),
        ('OUTBOUND',0,h),('HOLD',h,t),('RETURN',t,n),('last_1',n-4000,n),('last_0.5',n-2000,n),('all',0,n)]
    for key,delta in diffs(a,b,0,0,n):
        y=abs(delta).max(axis=1)
        for name,l,r in windows:
            cut=delta[l:r+1]
            table.append(dict(earlier=a.i,later=b.i,window=name,begin_s=l*DT,end_s=r*DT,signal=key,
                    max_abs=y[l:r+1].max(),max_L2=norm(cut).max(),component_rms=np.sqrt(np.mean(cut**2)),
                    absolute_integral=np.trapezoid(norm(cut),dx=DT),
                    signed_integral=np.trapezoid(cut[:,0],dx=DT) if cut.shape[1]==1 else None))
        for tol in (1.,.1,.01,1e-3,1e-4,1e-5,1e-6,1e-7,1e-8,1e-9,1e-10,1e-11,1e-12,1e-13):
            exceed=np.flatnonzero(y>tol)
            s=exceed[-1]+1 if len(exceed) else 0
            hits.append(dict(earlier=a.i,later=b.i,signal=key,threshold=tol,from_step=s if s<=n else None,
                from_s=s*DT if s<=n else None,remains_s=(n-s)*DT if s<=n else None,
                phase=PHASE[min(2,np.searchsorted(a.cuts[1:],s,'right'))] if s<=n else 'never'))
def analyze(tag):
    d=Data(tag);n=len(d.parts)
    assert read('checks/'+tag+'_continuity.json')['result']=='PASS'
    X=[cycle(d,i) for i in range(1,n+1)]
    save(tag+'_states',[dict(**m,**flat(x)) for a in X for m,x in a.bounds])
    boundary=[r for a,b in combinations(X,2) for r in distances(a,b)]
    save(tag+'_boundary_diffs',boundary)
    pairs=[survey(a,b) for a,b in combinations(X,2)]
    save(tag+'_pairs',pairs)
    print(tag,'pairwise',len(pairs),flush=True)
    lags=[]
    for k in range(1,n-1):
        subset=[r for r in pairs if r['earlier']>=2 and r['lag']==k]
        v=dict(lag=k,N=len(subset))
        for key in ('A_q_deg','phase_q_deg','phase_force_N','phase_Dvec_Ns','delta_JF_Ns','duration_delta_ms'):
            t=np.abs([r[key] for r in subset]);v[key+'_max']=t.max();v[key+'_median']=np.median(t)
        for key in ('q_deg','dq_deg_s','force_N','tau_Nm'):
            v['T_'+key]=max(r[key] for r in boundary if r['lag']==k and r['earlier']>=2 and r['event']=='T')
        lags.append(v)
    save(tag+'_lags',lags)
    detailed=[];windows=[];hits=[]
    for x,y in [(1,2),(2,3),(2,4),(2,5),(2,6),(2,10),(2,30),(5,6),(29,30)]:
        if y>n:continue
        a,b=X[x-1],X[y-1]
        for label,l,r,count,offset in slices(a,b):
            detailed.extend(direct(a,b,label,l,r,count,offset))
        for p in range(3):detailed.extend(normalized(a,b,p))
        if (x,y) in ((1,2),(2,3)):fade(a,b,windows,hits)
    save(tag+'_alignment',detailed);save(tag+'_windows',windows);save(tag+'_sensitivity',hits)
    print(tag,'alignments',len(detailed),flush=True)
if __name__=='__main__':
    for name in sys.argv[1:]:analyze(name)
