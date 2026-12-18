"""Join mono sched events to monotonic native and control records. Text trace resolution is 1 us."""
from metrics import *
from bisect import bisect_left,bisect_right

def partition(p):
    spans={r:[] for r in 'MPW'}
    pending={};entries=Counter();unpaired=Counter()
    for x in read(p/'sched.csv.gz'):
        t=d(x['time_ns']);r=x['role'];k=x['event'];entries[(r,k)]+=1
        if k=='out':
            if r in pending:unpaired[r]+=1
            pending[r]=dict(t=t,flag=x['state'],cpu=d(x['cpu']),waking=0,wakeup=0)
        elif k in ('waking','wakeup'):
            if r in pending:pending[r][k]=t
        elif k=='in' and r in pending:
            a=pending.pop(r)
            if t<a['t']:unpaired[r]+=1;continue
            w=a['wakeup']
            a['run']=t
            a['preempt']=a['flag'].startswith('R')
            a['rq']=a['t'] if a['preempt'] else w if a['t']<=w<=t else 0
            if not a['rq'] and t-a['t']>2000:unpaired[r]+=1
            spans[r].append(a)
    indexes={r:np.array([v['t'] for v in a],dtype=np.int64) for r,a in spans.items()}
    for r in spans:assert (np.diff(indexes[r])>=0).all()
    def overlaps(r,s,e):
        if not s or s>=e:return []
        a=indexes[r];v=spans[r];j=max(0,bisect_left(a,s)-1);end=bisect_left(a,e)
        return [q for q in v[j:end] if q['run']>s]
    def cost(r,s,e):
        off=rq=preempt=unknown=0
        for x in overlaps(r,s,e):
            lo=max(s,x['t']);hi=min(e,x['run']);off+=hi-lo
            if x['rq']:
                b=max(0,hi-max(lo,x['rq']));rq+=b
                if x['preempt']:preempt+=b
            else:unknown+=hi-lo
        return np.array([off,rq,preempt,unknown])*1.e-6
    return overlaps,cost,unpaired

def measure(tag,strict=False):
    p=R/tag
    E,c,ev=reconstruct(p);seg=segments(ev)
    z=np.load(p/'pacing.npy');sync=np.load(p/'sync.npy')
    assert len(z)==len(c) and len(sync)>0 and sync.shape[1]==24 and z.shape[1]==6
    assert (z[:,0]<=c[:,1]).all() and (c[:,1]<=z[:,4]).all() and (z[:,4]<=z[:,5]).all() and (z[:,5]<=c[:,2]).all()
    stats=obj(p,'sched.stats')
    assert not stats['unknown_format'] and not stats['lost'] and obj(p,'sched.finished')['removed']
    ov,cost,gaps=partition(p)
    if not stats['n']:raise AssertionError('missing sched events')
    # Per-step numeric arrays; 0 in kernel columns represents no confirmed match.
    n=len(c);K=np.zeros((n,5),dtype=np.int64)
    ids=np.flatnonzero(z[:,1]>0)
    for j in ids:
        rid='M' if j%20==19 and sync[j//20,17]==0 else 'P'
        lo=z[j,2];hi=z[j,3]
        q=[a for a in ov(rid,lo-1000,hi+1000) if a['t']>=lo-1000 and a['run']<=hi+1000 and a['wakeup'] and not a['preempt']]
        if len(q)==1:
            a=q[0]
            K[j,:4]=a['t'],a['waking'],a['wakeup'],a['run']
            K[j,4]=a['cpu']
    valid=K[:,2]>0
    wake=K[:,2];running=K[:,3];outtime=K[:,0]
    target=c[:,0];lag=c[:,1]-target;wall=c[:,2]-c[:,1]
    assert np.all(z[ids,1]==target[ids]-95000)
    np.savez_compressed(T/(tag+'_sched.npz'),out=K[:,0],waking=K[:,1],wakeup=wake,scheduled=running,cpu=K[:,4])
    fields={'native_lag':lag,'native_wall':wall,'mj_step2':z[:,5]-z[:,4],
         'sleep_elapsed':(z[:,3]-z[:,2])[ids],'return_vs_goal':(z[:,3]-z[:,1])[ids],
         'goal_to_waking':(K[:,1]-z[:,1])[valid & (K[:,1]!=0)],'goal_to_wakeup':(wake-z[:,1])[valid],
         'waking_to_wakeup':(wake-K[:,1])[valid & (K[:,1]!=0)],'wakeup_to_in':(running-wake)[valid],
         'in_to_return':(z[:,3]-running)[valid],'spin_tail':np.maximum(0,target[ids]-z[ids,3]),
         'P1_lag':lag[::20],'P19_lag':lag[18::20],'P20_lag':lag[19::20]}
    sched=dict(tag=tag,steps=n,sleep=len(ids),matched=int(valid.sum()),unmatched=int(len(ids)-valid.sum()),unpaired=str(dict(gaps)),kernel_rows=stats['n'],
        dropped=stats['lost'],late_return=int((z[ids,3]>target[ids]).sum()),late_wake=int((wake[valid]>target[valid]+1000).sum()),
        late_run=int(((wake<=target-1000)&(running>target+1000)&valid).sum()),steps_over250=int((lag>H).sum()),max_lag=lag.max()/M)
    for r in 'MPW':
        off,rq,pr,unk=cost(r,int(c[0,0]),int(c[-1,2]))
        sched.update({r+'_off':off,r+'_ready':rq,r+'_preempt':pr,r+'_unknown':unk})
    sync_rows=[];cases=[];sleep_delays=[]
    for j in np.flatnonzero((lag>80000)&(z[:,1]>0)):
        sleep_delays.append(dict(tag=tag,i=j//20,j=j%20+1,delay=lag[j]/M,goal=z[j,1],wait=z[j,2],out=outtime[j],
            waking=K[j,1],wakeup=wake[j],scheduled=running[j],returned=z[j,3],R=target[j],start=c[j,1]))
    for i,e in enumerate(ev):
        y=sync[i];step=i*20
        assert y[0]<=y[1]<=y[2]<=y[3]<=y[5]<=c[step,1] and c[step+18,2]<=y[6]<=y[7]<=y[23]
        assert y[16]<=e['arm'] and y[8]<=y[9]<=y[11]<=y[12] and y[17]==e['actor']
        assert e['offer']<=y[16] and y[12]<=e['returned']
        a0=e['begin'];a1=e['offer'];p0=c[step,0];p19=e['P19']
        aoff,arq,apr,aunk=cost('M',a0,a1)
        poff,prq,ppr,punk=cost('P',p0,p19)
        joff,jrq,jpr,junk=cost('M',y[8],y[12])
        actual_join=max(y[11],y[23])
        w=dict(tag=tag,i=i,phase=e['phase'],position=e['position'],branch=e['branch'],route=y[10],actor=y[17],
            dispatch_to_cpp=(y[0]-e['dispatch'])/M,submit_lock=(y[1]-y[0])/M,notify_pickup=(y[3]-y[2])/M,worker_to_P1=(c[step,1]-y[3])/M,
            lane_cpu=(y[22]-y[4])/M,main_to_offer_off=aoff,main_to_offer_rq=arq,main_preempt=apr,main_block=aoff-arq-aunk,
            phys_rq=prq,phys_preempt=ppr,phys_block=poff-prq-punk,join_lock=(y[9]-y[8])/M,join_total=(y[12]-y[8])/M,
            join_off=joff,join_rq=jrq,cv_delay=(y[12]-actual_join)/M if y[10] in (1,2) else None,
            p19_lock=(y[7]-y[6])/M,early_arm=(y[15]-y[13])/M if y[15] else None,
            last_to_read=(e['read']-e['P20'])/M if e['read'] and e['P20'] else None,
            before_veto=(e['veto']-e['read'])/M if e['veto'] else None,
            veto_permit=(e['permit']-e['veto'])/M if e['permit'] else None,
            install_cost=(e['install']-e['permit'])/M if e['install'] else None,
            installation_ack=(e['ack']-e['install'])/M if e['ack'] else None,
            ack_to_first=(e['first']-e['ack'])/M if e['first'] else None,
            ack_to_step2=(z[step+20,4]-e['ack'])/M if e['first'] else None)
        sync_rows.append(w)
        if not e['late']:continue
        # Last point at which the physical chain was caught up. P19 is always index 18.
        j=step+18
        while j>step and c[j-1,2]>c[j,0]:j-=1
        prev=np.r_[c[j,0],c[j:step+18,2]]
        extra=c[j:step+19,1]-np.maximum(c[j:step+19,0],prev)
        worst=j+int(np.argmax(extra))
        h=worst
        # This is the largest inter-step start gap on the unrecovered suffix, not a claim about the host OS.
        if h==step:
            label='first_dispatch' if e['dispatch']-e['R']>=y[3]-y[2] else 'first_notify'
        elif valid[h] and wake[h]>target[h]+1000:label='late_wakeup'
        elif valid[h] and running[h]>target[h]+1000:label='runnable'
        elif valid[h] and z[h,3]>target[h]+1000:label='resume_tail'
        elif cost('P',int(target[h]),int(c[h,1]))[2]>.005:label='preempt'
        else:label='other_gap'
        if max(wall[j:step+19])>max(extra):label='step_wall'
        cases.append(dict(**e,**{k:v for k,v in w.items() if k not in e},suffix_start=j-step+1,
                 gap_step=h-step+1,extra=extra.max()/M,largest_step=max(wall[j:step+19])/M,largest_step_id=int(np.argmax(wall[j:step+19]))+j-step+1,
                 start_gap_label=label,goal=z[h,1],wait_enter=z[h,2],sched_out=outtime[h],waking=K[h,1],wake=wake[h],scheduled=running[h],
                 returned_sleep=z[h,3],gap_due=target[h],gap_start=c[h,1],gap_end=c[h,2]))
    allstats=[dict(tag=tag,series=k,unit='ms',**bounds(seq/M)) for k,seq in fields.items()]
    for k in list(sync_rows[0])[7:] if sync_rows else []:
        arr=[q[k] for q in sync_rows if q[k] is not None]
        allstats.append(dict(tag=tag,series=k,unit='ms',**bounds(arr)))
    print(tag,sched,flush=True)
    return sched,allstats,sync_rows,cases,sleep_delays
def collect(tags):
    s=[];dist=[];sync=[];fails=[];late=[]
    for tag in tags:
        a,b,c,d0,e=measure(tag)
        s.append(a);dist.extend(b);sync.extend(c);fails.extend(d0);late.extend(e)
    write('kernel',s);write('trace_dist',dist);write('sync',sync,True);write('traced_misses',fails);write('late_returns',late)
if __name__=='__main__':
    collect(sys.argv[1:] or [r['tag'] for r in metadata() if r['variant'] in ('traced','spintrace')])
