"""Profile-only evidence for wake-up, active and gap delays.
Never infer a Windows preemption from an unaccounted interval alone.
"""
from host_exact import *
def report(tag):
    p=source_for(tag)
    v=np.load(p/'physical_thread.npy')
    c=np.vstack([np.load(p/'front_time.npy'),np.load(p/'native_clocks.npy')])
    assert np.array_equal(v[:,1],c[:,0]) and np.array_equal(v[:,2],np.arange(len(c))//20)
    raw=read(p,'front')[:-1]+read(p,'latency')[:-1]
    assert len(c)==len(raw)*20
    t=c[:,0];start=c[:,1];done=c[:,2];prior=v[:,0]
    assert (start>=t).all() and (start>=prior).all()
    counters=v[:,9:15]-v[:,3:9]
    core=v[:,8];same=counters[:,5]==0
    assert np.all(counters[:,:5]>=0)
    extra=start-np.maximum(prior,t)
    lag=start-t;due=prior-t;cpu=counters[:,0]
    stats=[];tails=[]
    for part,mask in [('all',np.arange(len(c))>=0),('awake',due>=0),('sleep_possible',due<-130000),
            ('old19',np.arange(len(c))%20==18),('old20',np.arange(len(c))%20==19)]:
        if mask.sum()==0:continue
        for unit,arr in [('cpu_wait',cpu),('non_cpu_approx',start-prior-cpu),('work_wall',done-start),('wake_excess',extra),('lateness',lag)]:
            y=arr[mask]/1000
            stats.append(dict(group=part,part=unit,n=len(y),units='us',p50=np.median(y),p95=np.percentile(y,95),
                  p99=np.percentile(y,99),maximum=max(y),above_250=int(sum(y>250)),voluntary=sum(counters[mask,1]),
                  involuntary=sum(counters[mask,2]),minor=sum(counters[mask,3]),major=sum(counters[mask,4]),migration=sum(~same[mask])))
    table(tag+'_probe',stats)
    rows=[];closed=False
    for i,a in enumerate(raw):
        s=i*20;ix=s+18;D=t[s]+T
        A=int(a['available_ns']);offer=int(a['offered_ns']);ack=int(a['ack_ns'])
        assert A>=done[ix] and A>=offer and ack>=A
        if A>D and not closed:
            k=s+np.argmax(extra[s:ix+1]);num=int(a['writer_ns'])
            if offer>D and done[ix]>D:cause='both_unavailable'
            elif offer>D:cause='candidate'
            elif done[ix]>D:cause='old19'
            elif num>D:cause='start_write'
            else:cause='inside_port'
            rows.append(dict(i=i,s=s,cause=cause,offer=(offer-D)/1000,old19=(done[ix]-D)/1000,slip=(A-D)/1000,
               wait_longest=k-s,late_release=lag[k]/1000,extra=extra[k]/1000,wait_wall=(start[k]-prior[k])/1000,
               wait_cpu=cpu[k]/1000,voluntary=counters[k,1],involuntary=counters[k,2],minor=counters[k,3],major=counters[k,4],
               parent_port=int(a['native_port']),cpu_before=core[k],cpu_after=v[k,14]))
        closed=A>D
    table(tag+'_leaders',rows)
    print(tag,len(rows),'leaders, max waiting (us)',max(extra)/1000,'migrations',sum(~same))
if __name__=='__main__':
    for t in sys.argv[1:]:report(t)
