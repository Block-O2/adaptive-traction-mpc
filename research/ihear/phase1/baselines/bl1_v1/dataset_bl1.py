"""Rebuild the Action–Effect table from BL1 runs. Only valid, distinct single changes get Q."""
import numpy as np
from pathlib import Path
import sys, json, csv, hashlib, math, itertools
from collections import defaultdict,Counter
from functools import lru_cache
P=Path(__file__).resolve().parent
R=P/'runs'
S=P/'scores'
def read(p):return json.loads(p.read_bytes())
def ser(x):
    if hasattr(x,'tolist'):return x.tolist()
    raise ValueError(type(x))
def js(x):return json.dumps(x,default=ser,ensure_ascii=False,allow_nan=False)
def lines(p,items):
    with p.open('x',encoding='utf-8') as f:
        for r in items:f.write(js(r)+'\n')
def csvout(p,rows):
    with p.open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        w.writeheader()
        for r in rows:w.writerow({k:js(v) if isinstance(v,(dict,list,tuple,np.ndarray)) else v for k,v in r.items()})
def clean(x):
    if isinstance(x,list):return [clean(t) for t in x]
    if isinstance(x,dict):return {k:clean(v) for k,v in x.items()}
    if isinstance(x,float) and not math.isfinite(x):return None
    return x
def sig(obj):return hashlib.sha256(js(obj).encode()).hexdigest()
@lru_cache(24)
def score(tag):return read(S/(tag+'.audit.json'))
@lru_cache(24)
def events(tag):return clean(read(R/tag/'events.json')['events'])
@lru_cache(4)
def arrays(tag):
    with np.load(R/tag/'native/trace.npz') as z:
        i=np.flatnonzero(z['stage']=='TASK')
        tr=[z[k][i] for k in ('time_s','physical_cuff_force_world_n','physical_cuff_moment_world_nm','reference_q_rad','evaluation_only_human_state_rad_rad_s','task_phase')]
    with np.load(S/(tag+'_writes.npz')) as w:
        return tr+[w[k] for k in ['native_cmd','native_qv','q','dq']]

def first(x,y,k,grid,human=False):
    n=min(len(x),len(y))
    diff=np.flatnonzero(np.any(x[:n]!=y[:n],axis=1))
    return None if not len(diff) else float((diff[0]-k+int(human))*grid)
def prefix(b,a,idx):
    b0=arrays(b)
    a0=arrays(a)
    e=events(b)[idx]
    assert e['obs']==events(a)[idx]['obs']
    k=np.argmin(abs(b0[0]-e['source']))
    assert abs(b0[0][k]-e['source'])<1e-9
    assert all(np.array_equal(x[:k*(20 if i in [6,7] else 1)],y[:k*(20 if i in [6,7] else 1)])
               for i,(x,y) in enumerate(zip(b0,a0)))
    return dict(prefix_equal=True,cmd_ms=first(b0[6],a0[6],20*k,.25),
        human_ms=first(b0[7][:,[0,1,8,9]],a0[7][:,[0,1,8,9]],20*k,.25,True),
        ref_ms=first(b0[8],a0[8],k,5),
        wrench_ms=first(np.c_[b0[1],b0[2]],np.c_[a0[1],a0[2]],k,5))
def horizons(tag,i):
    t,f,m,q,x,ph=arrays(tag)[:6]
    e=events(tag)[i]
    k=int(np.argmin(abs(t-e['source'])))
    assert abs(t[k]-e['source'])<1e-9 and ph[k]==e['obs']['phase']
    n=len(t)-1
    end=k+int(np.sum(ph[k:n]==ph[k]))
    sizes={'100':k+20,'500':k+100,'event':k+e['actual']['n'],'stage':end,'full':n}
    out={}
    for h,raw in sizes.items():
        j=min(n,raw)
        w=np.diff(t[k:j+1])
        def norm(y):return np.linalg.norm(y[k:j],axis=1)
        out[h]=dict(n=j-k,dt=t[j]-t[k],start=t[k],end=t[j],truncated_at_task=raw>n,
                    **{'JF':norm(f)@w,'JM':norm(m)@w})
    for y in ['JF','JM','dt']:
        assert abs(out['event'][y]-e['actual'][y])<1e-7
        assert abs(out['full'][y]-sum(r['actual'][y] for r in events(tag)[i:]))<1e-7
    return out

metrics='jf fmean fpeak jm mpeak time v vp a ap j jp track trackpeak fr frpeak'.split()
def pareto(d,keys):
    v=np.concatenate([np.atleast_1d(d[k]) for k in keys])
    return bool(np.all(v<=0) and np.any(v<0))
def diffs(a,b):
    x=score(a)['phases']
    y=score(b)['phases']
    d={k:np.asarray(x['TASK'][k])-y['TASK'][k] for k in metrics}
    d['time_term']=d['time']*(x['TASK']['fmean']+y['TASK']['fmean'])/2
    d['mean_term']=d['fmean']*(x['TASK']['time']+y['TASK']['time'])/2
    d['matched']=all(x[k]['n']==y[k]['n'] for k in ('OUTBOUND','HOLD','RETURN'))
    assert abs(d['time_term']+d['mean_term']-d['jf'])<1e-7
    d['pareto3']=pareto(d,['jf','jm','time'])
    d['pareto_all']=pareto(d,metrics)
    d['pct_saved']=-100*d['jf']/y['TASK']['jf']
    return d
def residual(e):
    p=e.get('proposal',{})
    if p.get('kind')!='position':return None
    u,v=p['deg']
    s=1 if e['obs']['phase']=='OUTBOUND' else -1
    a,b=s*u/115,s*v/110
    return dict(deg=p['deg'],dsigma=(a+b)/2,drho=a-b)
def control(o):
    return next(c for c in o['candidates'] if c['label']==o['greedy'])
def arm(h,root,tag,site,code,idx,kind):
    a,b=score(tag),score(root)
    e=events(root)[idx]
    assert e['site']==site and e['gate']=='B'
    obs=e['obs']
    assert all(x.get('proposal',{}).get('kind')=='B' for x in events(root)[idx:])
    control_row=tag==root
    snap=read(R/root/f'snapshot_{idx}.json')
    key=f'{h}_{kind}_{site}'
    data=dict(group=key,human=h,split=read(R/root/'start.json')['job']['split'],root=h+'early',
        parent=root,parent_hash=b['hashes']['trace'],snapshot=sig(snap),obs_hash=sig(obs),event=idx,site=site,
        family=kind,run=tag,code=code,space='B' if control_row else 'A0' if code.startswith('n') else 'A1',
        observation=obs,B_action=control(obs),native_mask=[c['feasible'] for c in obs['candidates']],
        generation=b['events'][idx]['raw_map'],status=a['status'],hard_verified=a['verified'],
        continuation='native_B_from_next_request',eligible=False,Q=None,advantage=None,quality_qualified=None)
    data['source_parent']=root
    data['source_snapshot']=data['snapshot']
    if not control_row:
        f=read(R/tag/'fork.json')
        source=f['parent']
        if source!=root:
            assert root==source+'Resume1'
            snap=read(R/source/f'snapshot_{idx}.json')
            data.update(source_snapshot=sig(snap),source_parent=source)
        j=read(R/tag/'joined.json')
        assert f['event']==idx and f['identical'] and f['restored']==snap
        assert j['unchanged'] and j['exit']==0 and j['key']==code
    ea=events(tag)[idx]
    assert ea.get('decision',{}).get('code')==code,(tag,code,ea)
    data.update(proposal=ea['proposal'],residual=residual(ea),gate=ea['gate'],reason=ea.get('reason'),
                certified=ea.get('certified'))
    if not a['verified']:
        data.update(failure_reason=a.get('reason') or a.get('abort'),interval_error=a.get('interval_error'))
        return data
    assert all(x['proposal']['kind']=='B' for x in events(tag)[idx+1:])
    pr=prefix(root,tag,idx)
    actual=a['events'][idx]
    valid=control_row or (ea['gate']=='certified' and actual['actual']['executed_action_delta_q_rad']!=
        b['events'][idx]['actual']['executed_action_delta_q_rad'] and pr['cmd_ms'] is not None and
        pr['ref_ms'] is not None and pr['human_ms'] is not None and 0<=pr['cmd_ms']<pr['human_ms'])
    if ea['gate'] in ['neutral','fallback_B']:assert a['hashes']==b['hashes'],tag
    data.update(implementation=actual,physical=pr,realized_task=a['phases']['TASK'],
                realized_delta=diffs(tag,root),eligible=bool(valid))
    if valid:
        q=horizons(tag,idx)
        ref=horizons(root,idx)
        delta={k:{z:q[k][z]-ref[k][z] for z in ['JF','JM','dt']} for k in q}
        for k,col in [('JF','jf'),('JM','jm'),('dt','time')]:
            assert abs(delta['full'][k]-data['realized_delta'][col])<1e-7
        data.update(Q=q,advantage=delta)
    return data
def jobs_for(names):
    jobs={}
    for k in names:
        table=read(P/'protocol'/('jobs_'+k+'.json'))
        for key,job in table.items():
            assert key not in jobs
            jobs[key]=job
    return jobs

def build(out,jobs,partial=False):
    out.mkdir()
    remap={}
    if 'D0back' in jobs:
        from resume_check import verify
        remap=verify(out)
        resume=read(P/'protocol/jobs_resume.json')
        jobs={(k+'Resume1' if k+'Resume1' in resume else k):v for k,v in jobs.items()}
    pool=[]; policies=[]; ledger=[]; stages=[]; fullrows=[]; missing=[]
    def record(tag,h,parent,kind):
        a=score(tag)
        raw=read(R/tag/'result.json')
        row=dict(human=h,run=tag,parent=parent,family=kind,status=a['status'],verified=a['verified'],
            reason=a.get('reason') or a.get('abort'),raw_s=raw['wall'],audit_s=a['audit_wall_s'])
        if tag!=parent:
            row['child_s']=read(R/tag/'joined.json')['wall']
            row['source_parent']=read(R/tag/'fork.json')['parent']
        if a['verified']:
            row.update(a['counts'])
            row['actual_interventions']=sum(e['gate']=='certified' for e in events(tag))
            row['fallback']=sum(e['gate']=='fallback_B' for e in events(tag))
            for ph,stats in a['phases'].items():stages.append(dict(human=h,run=tag,phase=ph,**stats))
        ledger.append(row)
    for root,job in jobs.items():
        h=job['human']
        kind=job.get('family','native')
        base=h+'early'
        if partial and not all((S/(t+'.audit.json')).exists() for t in [root,base]):continue
        record(root,h,root,kind)
        if not score(root)['verified'] or not score(base)['verified']:
            missing.append(dict(root=root,reason='invalid parent or B'))
            continue
        if not job.get('prefix'):
            assert score(root)['hashes']==score(base)['hashes'],root
            if h in ('D0','D1'):assert score(base)['hashes']==read(P.parent/'bl0_v1/scores'/('raw'+h[1]+'.json'))['hashes']
        seen=set()
        for i,e in enumerate(events(root)):
            site=e['site']
            if site not in job['sites']:continue
            seen.add(site)
            codes=job['sites'][site]
            if kind not in ('closed','supplement'):pool.append(arm(h,root,root,site,'B',i,kind))
            for code in codes:
                tag=f'{root}_e{i}_{code}'
                tag=remap.get(tag,tag)
                if partial and not (S/(tag+'.audit.json')).exists():continue
                record(tag,h,root,kind)
                if kind!='closed':
                    if kind=='supplement':
                        b=next(x for x in pool if x['group']==f'{h}_native_{site}' and x['code']=='B')
                        assert events(root)[i]['obs']==b['observation']
                        assert score(root)['hashes']==score(b['run'])['hashes']
                        prefix(b['run'],root,i)
                        x=arm(h,root,tag,site,code,i,'native')
                        x['supplementary']=True
                        pool.append(x)
                    else:
                        pool.append(arm(h,root,tag,site,code,i,kind))
                else:
                    f=read(R/tag/'fork.json')
                    j=read(R/tag/'joined.json')
                    assert f['identical'] and f['restored']==read(R/root/f'snapshot_{i}.json')
                    assert j['unchanged'] and j['exit']==0
                    if score(tag)['verified']:prefix(root,tag,i)
                    policies.append((h,tag,code,base))
        for site in set(job['sites'])-seen:missing.append(dict(root=root,site=site,reason='unvisited'))
    ids=set()
    for x in pool:
        if x['eligible']:
            identity=(x['human'],x['obs_hash'],tuple(x['implementation']['actual']['executed_action_delta_q_rad']))
            assert identity not in ids,(identity,x['run'])
            ids.add(identity)
        if x['family'] in ('after','twice') and x['code']!='B':
            policies.append((x['human'],x['run'],x['family']+'_'+x['code'],x['root']))
        if x['family']=='native' and x['site']+x['code'] in ['R1n09','R1n02','R4n08','R4K','O1M','O1M2','O1P','O1n02','R1M','R1M2']:
            policies.append((x['human'],x['run'],x['site']+'_'+x['code'],x['root']))
        flat={k:x.get(k) for k in 'group human split parent site run code space status gate reason eligible'.split()}
        if x['eligible']:
            for w,z in x['advantage'].items():
                for k,v in z.items():flat[k+'_'+w]=v
            flat.update(model_cost=x['implementation']['cost'])
        flat.update({'task_'+k:v for k,v in x.get('realized_delta',{}).items()})
        fullrows.append(flat)
    people=sorted({x['human'] for x in pool})
    for h in people:policies.append((h,h+'early','B',h+'early'))
    closed=[]
    decisions=[]
    for h,tag,code,base in policies:
        a=score(tag)
        row=dict(human=h,policy=code,run=tag,base=base,status=a['status'],verified=a['verified'])
        if a['verified']:
            acts=[]
            for i,e in enumerate(events(tag)):
                if e['proposal']['kind']!='B':acts.append([e['site'],e['decision']['code'],e['gate']])
                decisions.append(dict(human=h,policy=code,run=tag,site=e['site'],obs=e['obs'],
                      proposal=e['proposal'],decision=e['decision'],gate=e['gate'],reason=e.get('reason'),
                      implementation=a['events'][i],actual=e['actual']))
            row.update(attempts=acts,certified=sum(z[2]=='certified' for z in acts),
                JF=a['phases']['TASK']['jf'],JM=a['phases']['TASK']['jm'],T=a['phases']['TASK']['time'],
                **diffs(tag,base))
        closed.append(row)
    lines(out/'action_effect.jsonl',pool)
    links=[]
    for h in people:
        for kind,prev,site in [('after','native','R1'),('twice','after','R2')]:
            g=[x for x in pool if x['human']==h and x['family']==kind and x['code']=='B']
            if not g:continue
            ref=next(x for x in pool if x['human']==h and x['family']==prev and x['site']==site and x['code']=='n09')
            assert ref['eligible']
            x=g[0]
            assert score(x['run'])['hashes']==score(ref['run'])['hashes']
            assert all(e['obs']==f['obs'] for e,f in zip(events(x['run']),events(ref['run'])))
            links.append(dict(human=h,group=x['group'],B_run=x['run'],previous_arm=ref['run'],eight_equal=True))
    csvout(out/'continuations.csv',links)
    lines(out/'policy_events.jsonl',decisions)
    lines(out/'verified_QB.jsonl',[x for x in pool if x['eligible']])
    lines(out/'closed.jsonl',closed)
    csvout(out/'arms.csv',fullrows)
    csvout(out/'closed.csv',closed)
    csvout(out/'stages.csv',stages)
    csvout(out/'ledger.csv',ledger)
    lines(out/'missing.jsonl',missing)
    print(out,len(ledger),Counter(x['verified'] for x in ledger),'missing',missing)
    print(len(pool),len(ids),Counter((x['space'],x['gate']) for x in pool))
    return pool,closed
if __name__=='__main__':
    args=sys.argv[2:]
    build(P/sys.argv[1],jobs_for([k for k in args if k!='--partial']),'--partial' in args)

