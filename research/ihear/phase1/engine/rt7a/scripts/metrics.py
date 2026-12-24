"""P1 postprocessing from P0. Never imported by a controller. All times are monotonic ns unless noted."""
from pathlib import Path
import time,sys,csv,json,os,hashlib,gzip,itertools,bisect
import numpy as np
from collections import defaultdict,Counter
from storage import B,R
T=B/'tables'
H=250000;P=5000000;M=1000000
def read(q):
    with (gzip.open(q,'rt',encoding='utf-8-sig',newline='') if q.name.endswith('.gz') else q.open(encoding='utf-8-sig',newline='')) as f:
        return list(csv.DictReader(f,delimiter='\t' if q.name.endswith('.tsv') else ','))
def write(n,rows,compressed=False):
    if not rows:return
    filename=T/(n+'.csv'+('.gz' if compressed else ''))
    with (gzip.open(filename,'wt',encoding='utf8',newline='',compresslevel=2) if compressed else filename.open('w',encoding='utf8',newline='')) as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for x in rows for k in x)));w.writeheader();w.writerows(rows)
def obj(p,n):return json.loads((p/n).read_bytes())
def bounds(a):
    x=np.asarray(a,dtype=float);x=x[np.isfinite(x)]
    if not len(x):return dict(n=0)
    return dict(n=len(x),mean=x.mean(),p50=np.percentile(x,50),p90=np.percentile(x,90),p95=np.percentile(x,95),p99=np.percentile(x,99),p999=np.percentile(x,99.9),peak=x.max(),minimum=x.min())
def d(t):return int(t) if t not in (None,'') else 0
def metadata(series='xyt'):
    return [r for s in series if (B/'logs'/(s+'.tsv')).exists() for r in read(B/'logs'/(s+'.tsv'))]
def clocks(path):
    x=np.load(path/'front_time.npy')
    if (path/'native_clocks.npy').exists():x=np.vstack((x,np.load(path/'native_clocks.npy')))
    return x
def environment(p,E,end):
    info=obj(p,'shutdown.json')
    h=read(p/'background.csv');r=read(p/'threads.csv')
    valid=[v for v in h if E<=int(v['mono'])<=end]
    a=[v for v in h if int(v['mono'])<=E][-1];b=next((v for v in h if int(v['mono'])>=end),h[-1])
    v0=dict(tag=p.name,epoch=E,end=end,samples=len(valid),load0=a['load'],load1=b['load'],resource_start=a['mono'],resource_end=b['mono'])
    for k in ['cpu','cpu10','cpu15','cpu23']:
        v0[k+'_busy']=1-(int(b[k+'_idle'])-int(a[k+'_idle']))/max(1,int(b[k+'_sum'])-int(a[k+'_sum']))
    v0['MHz_pre']=','.join(q.split(':')[-1].strip() for i,q in enumerate(obj(p,'host.json')['mhz']) if i in [10,15,23])
    usage=[]
    for role,pred in [('M',lambda v:v['role']=='main'),('P',lambda v:v['role']=='tid' and v['affinity']=='10'),('W',lambda v:v['role']=='child' and d(v['pid'])==info['worker_pid'])]:
        vs=[v for v in r if pred(v) and E<=d(v['mono'])<=end]
        q=dict(tag=p.name,role=role,samples=len(vs))
        if len(vs)>1:
            assert len(set(v['tid'] for v in vs))==1
            a,b=vs[0],vs[-1]
            span=d(b['mono'])-d(a['mono'])
            delta={k:d(b[k])-d(a[k]) for k in 'cpu_ns vol invol minflt majflt slots'.split()}
            q.update(tid=a['tid'],cores=' '.join(sorted(set(v['core'] for v in vs))),affinity=' '.join(sorted(set(v['affinity'] for v in vs))),
                     ns=span,coverage=span/(end-E),util=delta['cpu_ns']/span,**delta)
        usage.append(q)
    return v0,usage
def event_window(p,i,r,c,E):
    task=i>=2048
    def v(a,b=None):return d(r.get(b if task and b else a))
    start=v('start','begin_ns');R0=v('nominal','release_ns');deadline=R0+P;G=deadline-H+1
    step=i*20
    assert v('s','n')==step and R0==E+i*P and v('deadline','deadline_ns')==deadline
    ready=v('ready_ns','candidate_ns');offer=v('offered_ns');dispatch=v('dispatch_ns')
    arr=v('available_ns');arm=v('prewrite_ns','arm_ns')
    written=v('writer_ns');restore=v('restore_ns')
    n19=c[step+18];n20=c[step+19] if step+19<len(c) else None
    p19=int(n19[2])
    e=dict(tag=p.name,i=i,k=i-2048 if task else '',phase=r['phase' if task else 'stage'],R=R0,D=deadline,G=G,
        source=v('source_ns'),begin=start,dispatch=dispatch,ready=ready,offer=offer,P1=int(c[step,1]),
        P19_start=int(n19[1]),P19=p19,arm=arm,writer=written,available=arr,restored=restore,actor=v('native_port'),
        P20_start=int(n20[1]) if n20 is not None else 0,P20=int(n20[2]) if n20 is not None else 0,
        returned=v('returned_ns','stage_join_ns'),read=v('physical_read_ns','veto_source_ns'),sample=v('sampled_ns'),
        veto=v('veto_ns','veto_read_ns'),permit=v('permitted_ns','authorized_ns'),install=v('installed_ns'),ack=v('ack_ns'),
        first=int(c[step+20,1]) if len(c)>step+20 else 0,frame_end=v('end','frame_end_ns'),
        candidate_cpu=(v('ready_cpu','candidate_cpu')-v('cpu','thread_start'))/M,candidate_wall=(ready-start)/M,
        frame_cpu=(v('cpu_until_frame_end') if task else v('cpu_end')-v('cpu'))/M if v('cpu_end','cpu_until_frame_end') else None,
        d5=(v('d5_cpu_end')-v('d5_cpu_start'))/M if task else None,vol=v('nvcsw'),invol=v('nivcsw'),minor=v('minflt'),major=v('majflt'),
        pull_slack=r.get('pull_slack_ns',''),poll=r.get('pulled',''),collected=r.get('collected_request',''),
        submitted=v('submitted_ns'),collect_end=v('collect_end_ns'),target=r.get('job_target',''),review=v('review_ns'))
    assert dispatch<=e['P1'] and e['source']<=ready<=offer and max(p19,offer)<=arm<=written and written>=G
    if arr:
        assert written<=arr<=restore
        assert v('availability_step')==max(step+19,(arr-E+H-1)//H)
        assert arr>deadline or 0<=deadline-arr<H
    if n20 is not None:
        assert restore<=e['P20_start']<=e['P20']
        if e['ack']:
            assert max(deadline,e['P20'])<=e['read']<=e['sample']<=e['veto']<=e['permit']<=e['install']<=e['ack']
            if e['first']:assert e['ack']<=e['first']
    a=arr or written
    e.update(offset=(a-deadline)/M,late=int(a>deadline),offset_what='available' if arr else 'writer_attempt',
        grid=(a-deadline+H-1)//H if arr else None,ack_lag=(e['ack']-deadline)/M if e['ack'] else None,
        first_lag=(e['first']-deadline)/M if e['first'] else None,begin_lag=(start-R0)/M,source_lag=(e['source']-R0)/M,
        dispatch_lag=(dispatch-R0)/M,p1_lag=(e['P1']-R0)/M,p19_lag=(p19-deadline)/M,offer_lag=(offer-deadline)/M,
        prep=(arm-max(p19,offer))/M,gate_wait=max(0,G-arm)/M,wake_gap=(written-max(G,arm))/M,
        write=(arr-written)/M if arr else None,rollback=(restore-arr)/M if arr else None)
    if not e['late']:cause='ok'
    elif offer>deadline and p19>deadline:cause='both'
    elif offer>deadline:cause='offer'
    elif p19>deadline:cause='P19'
    elif arm>deadline:cause='port'
    elif written>deadline:cause='gate'
    else:cause='write'
    e['branch']=cause
    return e
def reconstruct(p):
    E=obj(p,'front.json')['epoch'];c=clocks(p)
    assert np.all(c[:,0]==E+np.arange(len(c))*H) and np.all(c[:,1]>=c[:,0]) and np.all(c[:,2]>=c[:,1]) and np.all(c[1:,1]>=c[:-1,2])
    pre=read(p/'front.csv');task=read(p/'latency.csv') if (p/'latency.csv').is_file() else []
    rows=(pre[:-1]+task) if task else pre
    cycles=[]
    for i,r in enumerate(rows):
        if not r.get('writer_ns'):continue
        assert i==len(cycles)
        e=event_window(p,i,r,c,E)
        if i:
            prev=cycles[-1]
            assert prev['sample']==e['source'] and prev['ack']<=e['dispatch']
            e.update(prev_ack=prev['ack'],prev_p20=prev['P20'],prev_write=prev['available'])
        else:e.update(prev_ack=0,prev_p20=0,prev_write=0)
        e['chain_lag']=max(e['prev_ack']-e['R'],0)/M
        e['start_after_ack']=(e['begin']-e['prev_ack'])/M if i else None
        e['ack_to_offer']=(e['offer']-e['prev_ack'])/M if i else None
        cycles.append(e)
    return E,c,cycles
def segments(events):
    seg=[];base=None
    for e in events:
        if not e['late']:base=None;e.update(position='ok',seq=-1);continue
        if base is None:
            base=dict(tag=e['tag'],i=e['i'],phase=e['phase'],branch=e['branch'],length=0,worst=0,peak_i=e['i'])
            seg.append(base)
        e.update(position='first' if not base['length'] else 'follower',seq=base['length'],segment=base['i'])
        base['length']+=1
        if e['offset']>base['worst']:base['worst']=e['offset'];base['peak_i']=e['i']
    return seg
def planner(path,E,ev):
    work=obj(B/'raw'/path.name,'worker.json')
    bysha={x['output_sha']:x for x in work}
    plans=read(path/'plans.csv');early=read(path/'prefix_jobs.csv');output=[]
    for section,items in [('prefix',early),('task',plans)]:
        for v in items:
            w=bysha[v['output_sha']]
            i=int(v['idx']);begin=int(v['issue' if section=='task' else 'enqueued'])
            posted=int(v['post' if section=='task' else 'sent'])
            a,b=w['start'][0],w['finish'][0];s0,s1=w['send'],w['done']
            rx,decode=int(v['received']),int(v['decoded'])
            assert begin<=a<=b<=s0<=rx<=decode and s0<=s1 and int(v['ws'])==a and int(v['we'])==b
            r=dict(tag=path.name,section=section,idx=i,kind=v.get('kind',v.get('type')),issue=begin,post=posted,start=a,end=b,send=s0,done=s1,
                recv=rx,decoded=decode,compute=(b-a)/M,cpu=(w['finish'][1]-w['start'][1])/M,rx_delay=(rx-s1)/M,decode=(decode-rx)/M,
                packing=(s0-b)/M,send_call=(s1-s0)/M,turnaround=(decode-begin)/M)
            if section=='task':
                k=int(v['k']);due=E+(2048+k)*P;review=int(v['static'])
                assert decode<=review
                opportunity=[q for q in ev[2048+int(v['source']):2048+k] if q['pull_slack'] and q['target']==str(k) and q['ready']>=s1 and q['ready']<rx]
                skipped=[q for q in opportunity if int(q['pull_slack'])<1150000 and int(q['k'])+1<k and not q['submitted']]
                r.update(k=k,source=v['source'],due=due,review=review,postprocess=(review-decode)/M,review_lag=(review-due)/M,
                         send_lag=(s1-due)/M,sent_before_due=int(s1<=due),late=int(review>due),possible=len(opportunity),skipped=len(skipped))
            output.append(r)
    return output,len(work)
