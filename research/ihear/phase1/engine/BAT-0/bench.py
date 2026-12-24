"""Wall-clock benchmark. No dense reference, future labels or diagnostic scoring here."""
import os,random,time
from search import *
import pandas as pd

def summaries(df):
    rows=[]
    for scope,z in [('all',df),('D',df[df.group=='D']),('R1.2',df[df.group=='R1.2']),
                    ('R2',df[df.group=='R2']),('success',df[df.success]),('failure',df[~df.success]),
                    ('out',df[(df.group=='D')&(df.phase=='OUTBOUND')]),('return',df[(df.group=='D')&(df.phase=='RETURN')])]:
        if not len(z):continue
        for m in STAGES+['outer','unassigned']:
            a=z[m].to_numpy()
            rows.append(dict(scope=scope,stage=m,n=len(a),median=np.median(a),p95=np.percentile(a,95),
                p99=np.percentile(a,99),max=a.max(),gt25=(a>25).sum(),gt33_3=(a>33.3).sum(),gt50=(a>50).sum()))
    return pd.DataFrame(rows)

def main():
    assert os.sched_getaffinity(0)=={2}
    hist,stress,_=inputs()
    xs=hist+stress
    rows=[];rng=random.Random(20261214);warm={}
    start=time.time()
    for rep in range(-1,10):
        order=list(xs);rng.shuffle(order)
        for rank,x in enumerate(order):
            left=clock()
            e=plan(x)
            wall=(clock()-left)*1e-6
            st={m:e.stats[m]*1e-6 for m in STAGES}
            st['unassigned']=wall-sum(st[k] for k in STAGES if k not in ('total','refine'))
            chosen=e.chosen.s.digest if e.chosen else None
            assert warm.setdefault(x.id,chosen)==chosen
            rows.append(dict(rep=rep,order=rank,id=x.id,group=x.group,phase=x.phase,
                        success=e.chosen is not None,winner=e.chosen.group.lane if e.chosen else '',
                        digest=chosen,held_status=e.held_status,domain_status=e.why,
                        outer=wall,**st,**e.counts))
            del e
        print(rep,round(time.time()-start,2),flush=True)
    df=pd.DataFrame(rows)
    for key in ['dyn_nodes','quad_nodes','screen_nodes','attempts','timed','motion_ok','screened','coarse','fine','check_nodes','rechecks','bytes']:
        df[key]=df[key].fillna(0).astype(int)
    df.to_csv(OUT/'timings.csv',index=False)
    summary=summaries(df[df.rep>=0])
    summary.to_csv(OUT/'latency.csv',index=False)
    print(summary[summary.scope=='all'].round(4).to_string(index=False))
if __name__=='__main__':main()
