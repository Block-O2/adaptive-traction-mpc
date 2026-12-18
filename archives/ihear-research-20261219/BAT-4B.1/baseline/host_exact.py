"""Independent original-host timing definitions on the actual cold clock.
Absolute start, release, substep and Writer ledgers; no interval is repaired.
Numeric diagnostics do not certify the original host or the current simulator.
"""
import sys,os,csv,json
from pathlib import Path
from evidence import source_for
import numpy as np
from window_cost import table,read,stats
from itertools import groupby
out=Path(os.environ['CL_RUN'])
M=1_000_000; T=5*M; h=250000
def intervals(b,truth):
    i=0;v=[]
    for x,g in groupby(b):
        n=sum(1 for _ in g)
        if x==truth:v.append((i,n))
        i+=n
    return v
def continuity(b):
    good=intervals(b,True);bad=intervals(b,False)
    return dict(n=len(b),passed=sum(b),failure=len(b)-sum(b),first=bad[0][0] if bad else None,
           entry=bad[0][0] if bad else len(b),success=max([n for i,n in good] or [0]),
           consecutive=max([n for i,n in bad] or [0]),islands=len(bad))
def host(starts,epoch):
    # multirate.py and host_review.py
    due=epoch;first=0;roll=[];extra=skipped=0
    for i,t in enumerate(starts):
        skip=max(0,(t-due)//T)
        if t<due:extra+=1
        else:due+=(skip+1)*T
        skipped+=skip
        while first<i-1 and t-starts[first+1]>=1000000000:first+=1
        if t-starts[first]>=990000000:roll.append((t-starts[first])/(i-first)/M)
    gaps=np.diff(starts)/M
    p50,p95,p99,mx=np.percentile(gaps,[50,95,99,100])
    return dict(services=len(starts),skipped=skipped,extra=extra,miss_rate=skipped/(len(starts)+skipped),
                p50=p50,p95=p95,p99=p99,max=mx,over10=float(np.mean(gaps>10)),rolling=max(roll or [float('inf')]))
def get(p,f):return json.loads((p/(f+'.json')).read_text())
def check(t,metrics,verdict,flags):
    p=source_for(t)
    f=get(p,'front');grid=get(p,'grid');E=f['epoch'];N=f['n']
    assert f['mode'] in ('diagnostic','enforce') and f['m']==20 and grid['global_epoch']==E and grid['stage']=='COMPLETE'
    raw=np.vstack([np.load(p/'front_time.npy'),np.load(p/'native_clocks.npy')])
    assert (raw[:,0]==E+np.arange(len(raw))*h).all() and (raw[:,1]>=raw[:,0]).all()
    x=read(p,'front')[:-1];y=read(p,'latency')[:-1];events=x+y
    assert len(events)*20==len(raw) and len(x)*20==N
    plans=read(p,'plans');by={int(v['k']):v for v in plans}
    hrow=[];prev=None
    for i,v in enumerate(events):
        task=i>=len(x);k=i-len(x)
        def ns(a,b=None):return int(v[(b if b and task else a)])
        start=ns('start','read_start')
        assert i*20==ns('s','n')
        R=E+T*i;D=R+T
        read0=start if i==0 else int(prev['physical_read_ns'] if i<=len(x) else prev['veto_source_ns'])
        if i:assert int(prev['sampled_ns'])==ns('source_ns')
        assert R<=start<=ns('source_ns') and R<=read0<=ns('source_ns')
        a=raw[i*20:(i+1)*20]
        candidate=ns('ready_ns','candidate_ns')
        begin=ns('start','begin_ns')
        A=ns('available_ns');ack=ns('ack_ns');q=D-A
        install=ns('installed_ns')
        assert candidate<=ns('offered_ns')<=ns('writer_ns')<=A<=ns('restore_ns')<=a[19,1]<=a[19,2]<=install<=ack
        assert ns('source_ns')<=candidate and ns('source_ns')>=R
        target=max(ns('stage_step'),(A-E+h-1)//h)
        assert target==ns('availability_step') and 0<=E+target*h-A<=h
        src=ns('source_ns');cpu=ns('ready_cpu','candidate_cpu')-ns('cpu','thread_start')
        item=by.get(k)
        fork=not item or int(item['static'])<=R
        orig=not item or float(item['ready_ms'])<=float(item['cut_ms'])
        old=(not task or ns('stop_ns')<=R+3600000) and candidate<=R+4500000
        lastw=ns('ack_ns')-D
        j=ns('stage_step')-i*20
        assert 0<j<20 and a[j-1,2]<=ns('writer_ns')<=A<=a[j,1]
        r=dict(i=i,step=i*20,k=k,phase=v['phase' if task else 'stage'],group='TASK' if task else 'FRONT',
              veto=read0,start=start,source=src,begin=begin,A=A,ack=ack,grant=ns('permitted_ns','authorized_ns'),
              grid=R,fork=int(fork),legacy=int(orig),ok=int(target==20*(i+1)),native_j=j,
              isreview=int(bool(item)),deadline5=int(candidate<=D),old45=int(candidate<=R+4500000),
              backup36=int(not task or ns('stop_ns')<=R+3600000),ack498=int(ack<=R+4980000),
              path=int(fork and target==20*(i+1) and not v.get('fault') and not v.get('error')),
              start_delay=(start-R)/M,collect=(src-start)/M,begin_delay=(begin-R)/M,active=cpu/M,
              compute=(candidate-begin)/M,candidate=(candidate-R)/M,prewrite=(ns('offered_ns')-candidate)/M,
              submitted=(ns('offered_ns')-R)/M,load=(A-ns('writer_ns'))/M,window=(A-R)/M,
              q_left=q/M,Q=(E+target*h-A)/M,install_lag=(install-D)/M,ack_lag=lastw/M,
              a_to_ack=(ack-A)/M,previous_check=(a[19,2]-R)/M,
              act=np.sum(a[:,2]-a[:,1])/M,lag=np.max(a[:,1]-a[:,0])/M,
              physical_wait=(a[19,2]-a[0,1]-np.sum(a[:,2]-a[:,1]))/M,
              age=(D-src)/M,host_write_age=(A-src)/M,known_ms=(ack-src)/M,
              final_dispatch=(a[18,1]-a[18,0])/M,old_end=(a[19,2]-D)/M,
              candidate_wait=(candidate-begin-cpu)/M)
        hrow.append(r);prev=v
    table(t+'_services',hrow)
    for group in ['ALL','TASK','FRONT','TAKEOVER','REGULAR']:
        a=[r for r in hrow if group in (r['group'],'ALL') or r['k']>=0 and group==('TAKEOVER' if r['isreview'] else 'REGULAR')]
        for name in list(a[0])[list(a[0]).index('start_delay'):]:
            metrics.append(stats(t,group,name,[r[name] for r in a]))
        if group in ('FRONT','ALL','TASK'):
            for name in ['ok','path','deadline5','old45','backup36','ack498','fork','legacy']:
                flags.append(dict(tag=t,group=group,gate=name,**continuity([r[name] for r in a])))
            for scope in ['start','veto','begin']:
                review=host([r[scope] for r in a],a[0]['grid'])
                verdict.append(dict(tag=t,group=group,clock=scope,**review,A_late=sum(not r['ok'] for r in a),
                 max_lag_ms=max(r['lag'] for r in a),max_write_age_ms=max(r['host_write_age'] for r in a),
                 maximum_finish_slip_ms=max(r['ack_lag'] for r in a),host_qualified=False))
                if scope=='start':print(t,group,verdict[-1]['A_late'],round(review['max'],3),round(review['miss_rate'],6))
if __name__=='__main__':
    m=[];v=[];f=[]
    for t in sys.argv[1:]:check(t,m,v,f)
    table('timing',m);table('host',v);table('continuity',f)
