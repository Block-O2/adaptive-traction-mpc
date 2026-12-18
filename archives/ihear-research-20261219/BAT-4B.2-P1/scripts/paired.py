"""Whole-run estimands only. A fixed, balanced sequence is not a random assignment."""
from metrics import *
from statistics import mean,median
from math import comb
MAIN=['tail_p999_us','P19_heads']
def cells(rows,key):
    return [float(q[key]) for q in rows if q.get(key,'') not in ('',None)]
def sign(diffs):
    a=sum(x>0 for x in diffs);b=sum(x<0 for x in diffs);n=a+b
    return min(1.,2*sum(comb(n,k) for k in range(min(a,b)+1))/(2**n))
def flip(diffs):
    total=abs(sum(diffs))
    x=list(itertools.product([-1,1],repeat=len(diffs)))
    return sum(abs(sum(a*b for a,b in zip(seq,diffs)))>=total-max(1.,total)*1e-12 for seq in x)/len(x)
def describe(mode,s,k,a,b):
    v=[y-x for x,y in zip(a,b)];m=median(v);n=len(v)
    return dict(series=s,mode=mode,key=k,n=n,mean_A=mean(a),mean_B=mean(b),
       median_A=median(a),median_B=median(b),median_delta=m,mean_delta=mean(v),
       A_low=min(a),A_high=max(a),B_low=min(b),B_high=max(b),median_abs=median(map(abs,v)),max_abs=max(map(abs,v)),low=min(v),high=max(v),
       negative=sum(x<0 for x in v),tied=sum(x==0 for x in v),positive=sum(x>0 for x in v),p_sign=sign(v),p_flip_mean=flip(v),
       **{f'd{ix+1}':x for ix,x in enumerate(v)})
def paired(data):
    pairs=[];eff=[];totals=[];coverage=[]
    for mode in ('diagnostic','enforce'):
        for series,n in [('aa',4),('ab',8),('trace',2)]:
            runs=[e for e in data if e['mode']==mode and e['series']==series]
            if not runs:continue
            assert len(runs)==2*n,(mode,series,len(runs))
            index={(int(e['block']),e['arm']):e for e in runs}
            skip={'tag','series','mode','arm','order','block','variant','first_reason','failure_phase','world_epoch','epoch_end','first_bad_i','first_task_k'}
            keys=[k for k in runs[0] if k not in skip and len(cells(runs,k))==2*n]
            if mode=='enforce':
                keys=[k for k in keys if k in ('n','sim_s','complete','task_rows','M_util','P_util','W_util')]
            A=[index[(i,'A')] for i in range(1,n+1)]
            C=[index[(i,'B')] for i in range(1,n+1)]
            for i,(a,b) in enumerate(zip(A,C),1):
                assert (int(a['order']),int(b['order']))==((1,2) if i in (1,4,6,7) else (2,1))
                pairs.append(dict(series=series,mode=mode,block=i,a=a['tag'],b=b['tag'],order='AB' if int(a['order'])==1 else 'BA',
                                  **{k:float(b[k])-float(a[k]) for k in keys}))
            for key in keys:eff.append(describe(mode,series,key,cells(A,key),cells(C,key)))
            for arm,group in [('A',A),('B',C)]:
                values=cells(group,'sim_s')
                m=dict(mode=mode,series=series,arm=arm,runs=n,observed_avg=mean(values),observed_med=median(values),
                  completed=sum(int(x['complete']) for x in group),steps=sum(int(x['n']) for x in group),reached_task=sum(int(x['n'])>40960 for x in group))
                for k in 'rows late heads followers P19_heads offer_heads both_heads other_heads P19_past_D offer_past_D task_late cpu_gt5 tail_over100 tail_over250 tail_over500'.split():
                    m[k]=int(sum(cells(group,k)))
                for k in 'longest worst ack_max tail_peak_us'.split():m[k]=max(cells(group,k))
                if mode=='diagnostic':
                    for k in 'review_late send_late review_overlap union_late union_heads ack_count ack_after_D first_count first_after_D'.split():m[k]=int(sum(cells(group,k)))
                totals.append(m)
                if mode=='enforce':
                    for threshold in [1,2.5,5,7.5,10,10.24,12,15,17.5,20,22.21]:
                        coverage.append(dict(series=series,arm=arm,s=threshold,n=n,reached=sum(x>=threshold-1e-9 for x in values)))
    family=sorted([e for e in eff if e['series']=='ab' and e['mode']=='diagnostic' and e['key'] in MAIN],key=lambda x:x['p_sign'])
    assert len(family)==2
    adjusted=0
    for i,e in enumerate(family):
        adjusted=max(adjusted,min(1.,e['p_sign']*(len(family)-i)))
        e.update(p_holm=adjusted,significant=adjusted<=.05)
    write('pairs',pairs);write('effects',eff);write('totals',totals);write('strict_coverage',coverage)
def outcomes():
    data=read(T/'runs.csv');paired(data)
    remaining=[];stage=[];trends=[]
    for mode in ['diagnostic','enforce']:
        for s in ['aa','ab','trace']:
            for a in 'AB':
                sel=[e for e in data if e['mode']==mode and e['series']==s and e['arm']==a]
                if not sel:continue
                tags={v['tag'] for v in sel}
                for q in read(T/'onsets.csv'):
                    if q['tag'] not in tags:continue
                    remaining.append(q)
                if mode!='diagnostic':continue
                phases=[e for e in read(T/'phases.csv') if e['tag'] in tags]
                for ph in sorted(set(e['phase'] for e in phases)):
                    v=[e for e in phases if e['phase']==ph]
                    stage.append(dict(series=s,arm=a,phase=ph,**{k:sum(int(e[k]) for e in v) for k in 'n late heads followers P19 offer both other'.split()}))
                steps=[e for e in read(T/'phys_steps.csv') if e['tag'] in tags]
                for scope,g in sorted(set((x['scope'],x['position']) for x in steps)):
                    v=[x for x in steps if x['scope']==scope and x['position']==g]
                    trends.append(dict(series=s,arm=a,scope=scope,position=g,
                        **{k:median(cells(v,k)) for k in 'p50 p95 p99 p999 new_gap_p999_us incoming_p999_us'.split()},
                        **{k:int(sum(cells(v,k))) for k in 'n over50 over100 over250 over500 over1000 new_gap_250 incoming_250 over250_already_late over250_first_delay'.split()},max_us=max(cells(v,'peak'))))
    detail=[]
    keys='series mode arm reason'.split()
    for tup,n in sorted(Counter(tuple(q[k] for k in keys) for q in remaining).items()):
        xs=[q for q in remaining if tuple(q[k] for k in keys)==tup]
        detail.append(dict(zip(keys,tup),n=n,distinct_runs=len(set(q['tag'] for q in xs)),
            median_peak=median(cells(xs,'peak')),max_length=max(cells(xs,'length')),mean_cpu=mean(cells(xs,'cpu'))))
    write('reasons',detail);write('stage_summary',stage);write('step_summary',trends)
if __name__=='__main__':outcomes()
