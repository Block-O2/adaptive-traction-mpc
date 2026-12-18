"""Independent verification on the probe-enabled replicas. No merging with uninstrumented runs."""
from analyze import *
from sched_analysis import partition
def main():
    runs=[];timings=[];spins=[];jobs=[];hot=[];residual=[];outcomes=[]
    for entry in metadata('t'):
        z=meta(entry);tag=z['tag'];p=R/tag
        is_b=z['variant']=='spintrace'
        epoch,c,events=reconstruct(p)
        segments(events)
        t=np.load(p/'pacing.npy');s=np.load(p/'sync.npy')
        k=np.load(T/(tag+'_sched.npz'));wr=k['wakeup'];on=k['scheduled']
        ords=np.arange(len(c));phase_id=ords//20;position=ords%20+1
        tail=(position>=16)&(position<=19)
        site=c[:,0]-t[:,0];actual=t[:,1]!=0
        would_sleep=site>130000
        proposed=would_sleep&~tail if is_b else would_sleep
        assert np.all(t[:,0]>0)
        assert np.array_equal(proposed,actual)
        assert np.all(t[actual,1]==c[actual,0]-95000) and np.all(t[~actual,1:4]==0)
        assert np.all((c[:,1]>=t[:,0])&(c[:,1]>=c[:,0])&(t[:,4]>=c[:,1])&(t[:,4]<=t[:,5])&(t[:,5]<=c[:,2]))
        assert np.all((t[actual,2]>=t[actual,0])&(t[actual,3]>=t[actual,2])&(t[actual,3]<=c[actual,1]))
        assert np.all((t[1:,0]>=c[:-1,2]))
        assert np.all(((wr>0)&(on>0)) <= actual)
        assert obj(p,'sched.finished')['removed'] and obj(p,'sched.stats')['lost']==0
        ov,cost,drops=partition(p)
        # P0's pairing QC is separate from spin policy, ambiguous kernel matches are never imputed.
        close=len(c)==88840
        stages=np.array([e['phase'] for e in events]+['outside_window'])
        step_phase=stages[np.minimum(phase_id,len(stages)-1)]
        if close:assert (step_phase!='outside_window').all()
        for phase,select in [('all',np.ones_like(tail)),('COMMISSIONING',step_phase=='COMMISSIONING'),('ACTIVE_RECOVERY',step_phase=='ACTIVE_RECOVERY'),('TASK',phase_id>=2048)]:
            for window,mask in [('P1_15',position<=15),('P16_19',tail),('P20',position==20)]:
                ix=select&mask;n=ix.sum()
                if not n:continue
                h=ix&actual
                l=(c[:,1]-c[:,0])/1000
                r=dict(**z,phase=phase,window=window,n=int(n),original_sleep_gate=int((ix&would_sleep).sum()),sleep=int(h.sum()),matched=int((h&(wr>0)).sum()),
                       no_sleep=int((ix&~actual).sum()),arrived_late=int((ix&(site<0)).sum()),over100=int((ix&(l>100)).sum()),
                       late_on_entry100=int((ix&(l>100)&(site<0)).sum()),late_while_wait100=int((ix&(l>100)&(site>=0)).sum()),
                       lag_p999_us=np.percentile(l[ix],99.9),peak_us=np.max(l[ix]),
                       spin_elapsed_ms=float(np.sum((c[:,1]-np.where(actual,t[:,3],t[:,0]))[ix])/M),
                       policy_mismatch=int(np.count_nonzero((proposed!=actual)&ix)),early=int(np.count_nonzero((c[:,1]<c[:,0])&ix)))
                spins.append(r)
        diag=z['mode']=='diagnostic'
        fn=[]
        for e in events:
            i=e['i'];base=i*20
            if e['first']:
                j=base+20
                assert e['available']<=e['restored']<=e['P20_start']<=e['P20']<=e['read']<=e['sample']<=e['veto']<=e['permit']<=e['install']<=e['ack']<=e['first']<=t[j,4]
                assert e['D']==c[j,0]
                fn.append(dict(tag=tag,i=i,phase=e['phase'],D=e['D'],prewrite=e['available'],install=e['install'],ack=e['ack'],first=e['first'],step2=int(t[j,4]),
                        precheck_us=(t[j,4]-e['first'])/1000,first_lag=(e['first']-e['D'])/M,step2_lag=(t[j,4]-e['D'])/M,
                        source_to_step2=(t[j,4]-e['source'])/M,ack_to_step2=(t[j,4]-e['ack'])/M))
            if e['position']=='ok':continue
            part=cost('M',e['begin'],e['offer'])
            sj=base+18
            while sj>base and c[sj-1,2]>c[sj,0]:sj-=1
            band=c[sj:base+19]
            stalls=band[:,1]-np.maximum(band[:,0],np.r_[band[0,0],band[:-1,2]])
            j=sj+int(np.argmax(stalls))
            key=cost('P',int(max(c[j,0],c[j-1,2] if j>base else c[j,0])),int(c[j,1]))
            hot.append(dict(**z,i=i,phase=e['phase'],position=e['position'],branch=e['branch'],spot=j-base+1,
                O=e['offer_lag'],F=e['p19_lag'],over=e['offset'],gap=stalls.max()/M,entry=(t[j,0]-c[j,0])/M,
                sleep=int(actual[j]),waking_lag=(k['waking'][j]-c[j,0])/M if k['waking'][j] else None,
                ready_wait=(on[j]-wr[j])/M if wr[j] else None,physical_off=key[0],phys_rq=key[1],phys_preempt=key[2],phys_unknown=key[3],
                main_off=part[0],main_rq=part[1],main_preempt=part[2],main_unknown=part[3],candidate_cpu=e['candidate_cpu'],candidate_wall=e['candidate_wall']))
        timings.extend(fn)
        if close:
            plans,_=planner(p,epoch,events)
            attempts=read(p/'collect.csv')
            for q in plans:
                if q['section']!='task':continue
                a=[v for v in attempts if int(v['idx'])==q['idx']]
                success=[v for v in a if v['success']=='True']
                assert len(success)==1
                x=success[0];start=int(x['begin']);end=int(x['finish'])
                assert start<=q['recv']<=q['decoded']<=q['review']<=end
                off,rq,pre,unk=cost('W',q['start'],q['end'])
                st=Counter(k1['flag'] for k1 in ov('W',q['start'],q['end']) if k1['t']>=q['start'])
                jobs.append(dict(**z,idx=q['idx'],k=q['k'],wall=q['compute'],cpu=q['cpu'],send_lag=q['send_lag'],review_lag=q['review_lag'],
                    calls=len(a),after_send=(start-q['done'])/M,collect_ms=(end-start)/M,collect_cpu=(int(x['cpu1'])-int(x['cpu0']))/M,
                    worker_off=off,worker_runnable=rq,worker_unknown=unk,D=st['D'],S=st['S'],R=st['R']+st['R+']))
        for key in ['step2_lag','first_lag','precheck_us','source_to_step2','ack_to_step2']:
            if fn:dist(outcomes,z,'first_action',key,[r[key] for r in fn])
        if len(events):
            vals=(s[:len(events),22]-s[:len(events),4])/M
            dist(outcomes,z,'native','lane_cpu_ms',vals)
        ok=tail&(site>=0)&~actual
        runs.append(dict(**z,steps=len(c),policy_mismatch=int(np.count_nonzero(proposed!=actual)),direct_spin_steps=int(sum(tail)) if is_b else 0,
              tail_sleep=int((tail&actual).sum()),tail_in_time_no_sleep=int(ok.sum()),tail_entry_behind=int((tail&(site<0)).sum()),
              tail_missed_by_100us_after_early_arrival=int((ok&(c[:,1]>c[:,0]+100000)).sum()),early=int(sum(c[:,1]<c[:,0])),
              observed_actions=len(fn),unmatched=int(sum(actual&(wr==0))),unpaired=str(dict(drops))))
        print(tag,runs[-1],flush=True)
    write('trace_runs',runs);write('trace_positions',spins);write('trace_actions',timings,True);write('trace_jobs',jobs)
    write('trace_onsets',hot);write('trace_quantiles',outcomes)
if __name__=='__main__':main()
