"""P1. Reconstruct raw timed windows without any import of the online controller.
Use the untouched epoch, native release points and C1b definition from P0.
"""
from metrics import *
from statistics import median

STEP_GROUPS={'P1':[1],'P2_15':list(range(2,16)),'P15':[15],'P16':[16],'P17':[17],'P18':[18],'P19':[19],'P20':[20],'tail':[16,17,18,19]}
def meta(r):
    return dict(tag=r['tag'],series=r['kind'],mode=r['mode'],block=int(r['block']),order=int(r['order']),arm=r['arm'].upper(),variant=r['variant'])
def array_stats(values):
    a=np.array(values,dtype=float)
    q=np.percentile(a,[50,95,99,99.9])
    return dict(n=len(a),mean=float(np.mean(a)),p50=q[0],p95=q[1],p99=q[2],p999=q[3],peak=float(max(a)),minimum=float(min(a)))
def first_problem(p):
    f=obj(p,'front.json')
    g=obj(p,'grid.json') if (p/'grid.json').exists() else {}
    a=f.get('error') or g.get('first_failure') or {}
    return a.get('failure',a.get('reason','')),a.get('at',a.get('at_ns')),a.get('k'),g
def dist(a,z,scope,key,values):
    x=array_stats(values)
    a.append(dict(**z,scope=scope,key=key,**x))
    return x
def native_stats(z,c,events,summary,step_rows):
    lag=(c[:,1]-c[:,0])/1000
    act=(c[:,2]-c[:,1])/1000
    # Distinguish carrying a late predecessor from starting late after becoming eligible.
    earliest=np.maximum(c[:,0],np.r_[c[0,0],c[:-1,2]])
    debt=(earliest-c[:,0])/1000
    gap=(c[:,1]-earliest)/1000
    assert min(gap)>=0
    pos=np.arange(len(c))%20+1
    phase=np.array([x['phase'] for x in events]+['unissued'])
    idx=np.arange(len(c))//20
    labels=phase[np.minimum(idx,len(phase)-1)]
    scopes={'all':np.full(len(c),True),'prefix':idx<2048,'task':idx>=2048,'COMMISSIONING':labels=='COMMISSIONING','ACTIVE_RECOVERY':labels=='ACTIVE_RECOVERY'}
    for scope,mask in scopes.items():
        if not np.any(mask):continue
        for g,steps in STEP_GROUPS.items():
            v=mask&np.isin(pos,steps)
            if not np.any(v):continue
            a=lag[v];b=act[v];u=array_stats(a)
            extra={f'over{t}':int((a>t).sum()) for t in (50,100,250,500,1000)}
            extra.update(new_gap_p999_us=np.percentile(gap[v],99.9),incoming_p999_us=np.percentile(debt[v],99.9),
                new_gap_250=int(sum(gap[v]>250)),incoming_250=int(sum(debt[v]>250)),
                over250_already_late=int(np.count_nonzero((lag[v]>250)&(debt[v]>0))),
                over250_first_delay=int(np.count_nonzero((lag[v]>250)&(debt[v]==0))))
            step_rows.append(dict(**z,scope=scope,position=g,**u,**extra,active_p99=np.percentile(b,99),active_max=max(b)))
            if scope=='all':
                for key in ('p50','p99','p999','peak'):summary[g+'_'+key+'_us']=u[key]
                for k in ('over100','over250','over500','new_gap_p999_us','new_gap_250','incoming_250','over250_already_late','over250_first_delay'):summary[g+'_'+k]=extra[k]
    summary.update(native_n=len(c),min_start_ns=int(min(c[:,1]-c[:,0])),early_steps=int(np.count_nonzero(c[:,1]<c[:,0])),active_step_us=float(np.mean(act)))
def onset(z,ev,c,segments0,record,headlines,followers):
    stems={q['i']:q for q in segments0}
    for i,e in enumerate(ev):
        if not e['late']:continue
        F=e['P19'];D=e['D'];n=i*20
        j=n+18
        while j>n and c[j-1,2]>c[j,0]:j-=1
        sub=c[j:n+19]
        extra=sub[:,1]-np.maximum(sub[:,0],np.r_[sub[0,0],sub[:-1,2]])
        active=sub[:,2]-sub[:,1]
        assert F-int(sub[0,0])==sum(active)+sum(extra)
        # A single early dispatch or late P15 can reach the spin interval with debt.
        u=j-n+int(np.argmax(extra))+1;v=j-n+int(np.argmax(active))+1
        pressure=max(0,int(c[n+14,2]-c[n+15,0]))/M
        # Reconstruction for attribution alone. Keep measured in-step intervals from P16 to P19.
        bound=int(c[n+14,2])
        for release,start,end in c[n+15:n+19]:bound=max(bound,int(release))+int(end-start)
        assert bound<=F
        largest=int(max(extra));slow=int(max(active))
        physical='active' if slow>largest else 'dispatch' if u==1 else 'pre16_gap' if u<16 else 'tail_gap'
        if e['branch'] not in ('P19','both'):physical=''
        delta=(e['offer']-e['prev_ack'])/M if i else None
        reason='unclassified'
        if e['branch']=='P19':reason='P19_'+physical
        elif e['branch']=='offer':
            if e['ready']<=D:reason='offer_after_ready'
            elif e['candidate_cpu']>5:reason='candidate_cpu_gt5'
            elif i and delta<=5:reason='carry_and_offer'
            elif e['candidate_wall']-e['candidate_cpu']>1:reason='candidate_non_cpu'
            else:reason='offer_time'
        else:reason=e['branch']
        sg=stems[e['segment']]
        rec=dict(**z,i=i,k=e['k'],phase=e['phase'],position=e['position'],seq=e['seq'],head=sg['i'],length=sg['length'],
                 branch=e['branch'],event=e['offset_what'],lag=e['offset'],peak=sg['worst'],grid=e['grid'],reason=reason,
                 F=e['p19_lag'],O=e['offer_lag'],candidate_lag=(e['ready']-D)/M,prep=e['prep'],gate=e['gate_wait'],after_gate=e['wake_gap'],
                 write=e['write'],begin=e['begin_lag'],cpu=e['candidate_cpu'],wall=e['candidate_wall'],frame_cpu=e['frame_cpu'],d5=e['d5'],
                 prev_ack=e['chain_lag'],ack_offer=delta,dispatch=e['dispatch_lag'],P1=e['p1_lag'],debt16=pressure,F_after_P15_floor=(bound-D)/M,waiting_effect=(F-bound)/M,
                 suffix_start=j-n+1,suffix_active=sum(active)/M,suffix_stall=sum(extra)/M,gap_step=u,gap=largest/M,active_step=v,active_max=slow/M,
                 physical=physical,vol=e['vol'] if i>=2048 else None,invol=e['invol'] if i>=2048 else None,
                 minor=e['minor'] if i>=2048 else None,major=e['major'] if i>=2048 else None,actor=e['actor'],
                 recovery=ev[sg['i']+sg['length']]['offset'] if sg['i']+sg['length']<len(ev) else None)
        for r in range(14,20):rec[f'P{r}_lag_us']=(c[n+r-1,1]-c[n+r-1,0])/1000
        record.append(rec)
        if e['position']=='first':headlines.append(rec)
        else:
            prev=ev[i-1]
            assert prev['late'] and prev['available']<=prev['ack']<=e['dispatch']
            a=prev['available']-prev['D'];b=prev['ack']-prev['available'];d0=e['offer']-prev['ack']
            assert (a+b+d0-P)==e['offer']-D
            followers.append(dict(**z,i=i,head=e['segment'],branch=e['branch'],previous_lag=a/M,A_to_ACK=b/M,ACK_to_offer=d0/M,offer_lag=e['offer_lag'],A_lag=e['offset']))
def measurements(entries):
    run=[];steps=[];phase_rows=[];profiles=[];plan_rows=[];usage=[];host=[];cycles=[];failed=[];onsets=[];carry=[];strict=[];allfaults=[]
    for entry in entries:
        assert int(entry['exit'])==0,entry
        z=meta(entry);p=R/z['tag'];diag=z['mode']=='diagnostic';t=z['tag']
        E,c,ev=reconstruct(p);sg=segments(ev)
        reason,when,k,g=first_problem(p)
        n=len(c);done=n==88840 and len(ev)==4442
        sh=obj(p,'shutdown.json')
        assert n==sh['step']==sh['native_rows'] and sh['closed'] and not sh['unknown'] and not sh['new_steps'] and not sh['active']
        assert done if diag else (bool(reason) or done and not sg)
        if done:assert sh['status']=='COMPLETE'
        if not diag:
            if reason:
                assert sh['first']['message']==reason
                assert sh['first']['step']+sh['first']['issued']==n
            else:assert not sh['first'] and not g.get('first_failure') and obj(p,'stage.json')['enforce']
        # No future observations. The first comparison is against the source grid, not wall in an earlier session.
        assert all(e['source']>=e['R'] for e in ev)
        assert all(e['read']>=e['D'] for e in ev if e['read'])
        assert all(e['P1']>=e['R'] for e in ev)
        assert all(e['ack']<=e['first'] for e in ev if e['first'] and e['ack'])
        assert all(not e['available'] or e['available']>e['D']-H for e in ev)
        h,u=environment(p,E,c[-1,2]);host.append(h);usage.extend(u)
        r=dict(**z,n=n,complete=int(done and not reason),finished=int(done),sim_s=n*.00025,first_reason=reason,
            actual_failure_s=(when-E)/1e9 if when else None,first_task_k=k,load0=h['load0'],load1=h['load1'],host_busy=h['cpu_busy'],
            rows=len(ev),task_rows=max(0,len(ev)-2048),world_epoch=E,epoch_end=int(c[-1,2]),source_min_ns=min([e['source']-e['R'] for e in ev] or [None]),
            failure_phase=(ev[-1]['phase'] if ev and not diag and reason else ''))
        for a in u:
            role=a['role'];v0=a.get('util')
            if v0 is not None:
                expected={'M':'15','P':'10','W':'23'}[role]
                assert a['cores']==a['affinity']==expected
            r[role+'_util']=v0;r[role+'_ms_5ms']=v0*5 if v0 is not None else None
            for key in 'vol invol minflt majflt coverage'.split():r[role+'_'+key]=a.get(key)
        native_stats(z,c,ev,r,steps)
        onset(z,ev,c,sg,failed,onsets,carry)
        bad=[q for q in ev if q['late']]
        heads=[q for q in bad if q['position']=='first']
        def count(branch):return sum(x['branch']==branch for x in heads)
        late_ack=[x['ack_lag'] for x in ev if x['ack']]
        r.update(late=len(bad),heads=len(sg),followers=len(bad)-len(sg),longest=max([s['length'] for s in sg] or [0]),
           worst=max([x['offset'] for x in bad] or [0]),task_late=sum(x['i']>=2048 for x in bad),
           P19_heads=count('P19'),offer_heads=count('offer'),both_heads=count('both'),other_heads=count('gate')+count('write')+count('port'),
           P19_past_D=sum(x['P19']>x['D'] for x in ev),offer_past_D=sum(x['offer']>x['D'] for x in ev),
           cpu_gt5=sum(x['candidate_cpu']>5 for x in ev),O_before_F=sum(x['offer']<x['P19'] for x in ev),
           actor_main=sum(x['actor']==0 for x in ev),ack_count=len(late_ack),ack_after_D=sum(y>0 for y in late_ack),
           first_count=sum(bool(x['first']) for x in ev),first_after_D=sum(x['first']>x['D'] for x in ev),
           ack_max=max(late_ack or [0]),first_bad_i=heads[0]['i'] if heads else None)
        if not diag:
            x=ev[-1] if ev and reason and ev[-1]['late'] else {}
            extra={}
            if reason and not x:
                source=(g.get('first_failure') or {}).get('step',sh['first']['step'])
                k0=2048+k if k is not None else source//20
                extra.update(fork=source,decision_ns=when,decision_lag=(when-(E+k0*P))/M)
                if k is not None:
                    w=[a for a in obj(B/'raw'/t,'worker.json') if a['token'].get('fork')==k0*20]
                    if w:
                        a=w[-1]
                        extra.update(worker_start=a['start'][0],worker_end=a['finish'][0],worker_send=a['send'],worker_done=a['done'],
                          send_after_reject=(a['done']-when)/M,worker_wall=(a['finish'][0]-a['start'][0])/M,
                          worker_cpu=(a['finish'][1]-a['start'][1])/M,worker_minor=a['finish'][7]-a['start'][7],worker_major=a['finish'][8]-a['start'][8])
                        r['failure_phase']=a['token']['phase']
            strict.append(dict(**z,steps=n,sim_s=r['sim_s'],elapsed_s=r['actual_failure_s'],complete=r['complete'],reason=reason or 'COMPLETE',
                 phase=r['failure_phase'],index=x.get('i',2048+k if k is not None else None),k=k,branch=x.get('branch','other' if reason else ''),event=x.get('offset_what'),
                 over=x.get('offset'),p19_lag=x.get('p19_lag'),offer_lag=x.get('offer_lag'),cpu=x.get('candidate_cpu'),
                 prev_ack=x.get('chain_lag'),issued=sh['first']['issued'] if sh['first'] else 0,new_steps=sh['new_steps'],denial=sh.get('denial'),**extra))
        if done:
            plans,workers=planner(p,E,ev);plan_rows.extend(plans)
            q=[a for a in plans if a['section']=='task']
            review={2048+a['k'] for a in q if a['late']};aa={x['i'] for x in bad};union=aa|review
            r.update(plans=len(q),review_late=len(review),send_late=sum(x['send_lag']>0 for x in q),
                review_overlap=len(aa&review),union_late=len(union),union_heads=sum(i-1 not in union for i in union))
            for a in q:
                if a['late']:allfaults.append(dict(**z,i=a['k']+2048,source=a['source'],k=a['k'],send_lag=a['send_lag'],review_lag=a['review_lag'],
                    compute=a['compute'],cpu=a['cpu'],overlap=int(a['k']+2048 in aa)))
            assert len(q)>0
            for key in ['compute','cpu','packing','send_call','rx_delay','decode','postprocess','review_lag','send_lag']:
                d0=dist(profiles,z,'planning',key,[a[key] for a in q])
                for a in ('mean','p50','p99','peak'):r['worker_'+key+'_'+a]=d0[a]
            r.update(initial_plan_wall=q[0]['compute'],initial_plan_cpu=q[0]['cpu'],initial_plan_margin=-q[0]['review_lag'])
            a=ev[2048:]
            for key in ['frame_cpu','candidate_cpu','candidate_wall','d5','begin_lag','chain_lag','ack_to_offer','offer_lag','p19_lag','offset','ack_lag','first_lag']:
                d0=dist(profiles,z,'task',key,[x[key] for x in a if x[key] is not None])
                for field in ('mean','p50','p99','p999','peak'):r['task_'+key+'_'+field]=d0[field]
            for key in ['vol','invol','minor','major']:r['task_'+key]=sum(x[key] for x in a)
            for row in ev:
                D=row['D']
                row.update(veto_lag=(row['veto']-D)/M,permit_lag=(row['permit']-D)/M,install_lag=(row['install']-D)/M,
                    P20_lag=(row['P20']-D)/M,ack_first=(row['first']-row['ack'])/M if row['first'] else None,
                    source_first=(row['first']-row['source'])/M if row['first'] else None)
            for key in ['offset','p19_lag','P20_lag','offer_lag','prep','gate_wait','wake_gap','write','veto_lag','permit_lag','install_lag','ack_lag','first_lag','ack_first','source_first']:
                d0=dist(profiles,z,'all',key,[x[key] for x in ev if x[key] is not None])
                for field in ('mean','p50','p99','p999','peak'):r[key+'_'+field]=d0[field]
            for name in ('COMMISSIONING','ACTIVE_RECOVERY','TASK','OUTBOUND','HOLD','RETURN'):
                sub=[x for x in ev if (name=='TASK' and x['i']>=2048) or x['phase']==name]
                f=[x for x in sub if x['late']];u0=Counter(x['branch'] for x in f if x['position']=='first')
                phase_rows.append(dict(**z,phase=name,n=len(sub),late=len(f),heads=sum(u0.values()),followers=len(f)-sum(u0.values()),
                    P19=u0['P19'],offer=u0['offer'],both=u0['both'],other=u0['port']+u0['gate']+u0['write']))
            if diag:cycles.extend(ev)
        run.append(r)
        print(t,n,len(bad),len(sg),r['P19_heads'],r['tail_p999_us'],reason or 'COMPLETE',flush=True)
    for name,data in [('runs',run),('phys_steps',steps),('profiles',profiles),('phases',phase_rows),('plans',plan_rows),('host',host),('usage',usage),('windows',failed),('onsets',onsets),('carry',carry),('strict',strict),('reviews',allfaults),('cycles',cycles)]:
        write(name,data,name=='cycles')
    return run
if __name__=='__main__':
    rows=metadata()
    if sys.argv[1:]:rows=[v for v in rows if v['tag'] in sys.argv[1:]]
    measurements(rows)
