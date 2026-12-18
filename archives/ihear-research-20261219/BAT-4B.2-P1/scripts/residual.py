"""Post hoc diagnostics on measured events only. Never imported while capturing."""
from metrics import *
from sched_analysis import partition
def main():
    gaps=[];gates=[];struct=[]
    for v in metadata():
        tag=v['tag'];p=R/tag
        E=obj(p,'front.json')['epoch'];c=clocks(p)
        # One native step per row. Count only new delays, without the debt already present at release.
        mask=np.isin(np.arange(len(c))%20,[15,16,17,18])
        elapsed=c[:,1]-np.maximum(c[:,0],np.r_[c[0,0],c[:-1,2]])
        prefix=read(p/'front.csv');task=read(p/'latency.csv') if (p/'latency.csv').exists() else []
        events=prefix[:-1]+task if task else prefix
        for j in np.flatnonzero(mask&(elapsed>H)):
            i=int(j)//20
            r=events[i] if i<len(events) else {}
            D=E+(i+1)*P
            event=d(r.get('available_ns')) or d(r.get('writer_ns'))
            gaps.append(dict(tag=tag,i=i,step=j%20+1,new_us=elapsed[j]/1000,prev_to_release_us=(c[j-1,2]-c[j,0])/1000,
                    active_us=(c[j,2]-c[j,1])/1000,phase=r.get('phase',r.get('stage')),F_ms=(c[i*20+18,2]-D)/M,
                    O_ms=(d(r['offered_ns'])-D)/M if r.get('offered_ns') else None,event_ms=(event-D)/M if event else None))
        if not tag.startswith('t'):continue
        # Characterize every observed attempt which became late between arming and writer entry.
        for i,r in enumerate(events):
            D=E+(i+1)*P
            arm=d(r.get('arm_ns' if i>=2048 else 'prewrite_ns'));W=d(r.get('writer_ns'))
            if not arm or not (arm<=D<W):continue
            ov,cost,un=partition(p)
            role='P' if int(r['native_port']) else 'M'
            G=D-H+1
            spans=ov(role,arm,W);off,rq,pre,unk=cost(role,arm,W)
            gates.append(dict(tag=tag,i=i,role=role,arm_to_gate_us=(G-arm)/1000,
                gate_wait_release=int(G-arm>H),G_to_W_us=(W-G)/1000,W_lag_us=(W-D)/1000,
                overlaps=len(spans),off_us=off*1000,runnable_us=rq*1000,preempt_us=pre*1000,unknown_us=unk*1000))
    for x in read(T/'onsets.csv'):
        if x['mode']!='diagnostic' or x['series']!='ab':continue
        p=float(x['prev_ack']);o=float(x['ack_offer']);pre=float(x['candidate_lag'])
        assert abs(p+o-5-float(x['O']))<1.e-7
        struct.append(dict(tag=x['tag'],i=x['i'],branch=x['branch'],reason=x['reason'],length=x['length'],
          prev_ack_lag_ms=p,prev_ack_to_O_ms=o,candidate_lag_ms=pre,offer_lag_ms=x['O'],
          F_lag_ms=x['F'],V_lag_ms=x['lag'],CPU_gt5=int(float(x['cpu'])>5),ACK_to_O_gt5=int(o>5),
          candidate_late=int(pre>0),before_P16_debt_ms=x['debt16'],earliest_F_given_P15_ms=x['F_after_P15_floor']))
    write('new_tail_gaps',gaps)
    write('gate_breaks',gates)
    write('critical_paths',struct)
    print(len(gaps),'tail new gaps over 250 us',len(gates),'traced gate failures',len(struct),'diagnostic heads')
if __name__=='__main__':main()

