"""Per-prefix analytical inverse and actual event ledger, never a trajectory splice."""
from outcomes import *
from scipy.special import ndtr
from scipy.spatial.distance import cdist
from h_policy import EventPolicy,suggest
DEG=180/np.pi
def speed(q,o,goal):
    V=np.radians([22.5,37.5]);a=np.radians([75.,150.])
    rem=goal-q;step=q-o['request_q_dq'][:2]
    cap=np.minimum.reduce([V,np.sqrt(2*a*np.minimum(abs(rem),abs(step))),a*abs(rem)/V])
    v=np.where(rem*step>0,np.sign(step)*np.minimum(cap,V/1.875),0.)
    if np.max(abs(rem))<=np.radians(1.):v[:]=0
    return v,cap
def decode(u,o,goal):
    _,b=observe(o)
    st=np.array(o['estimated_q_dq'][:2]);r=goal-st
    alpha=np.abs(b)/SPAN+.05*u[:2]
    projection=np.clip(alpha,0,.2)
    q=st+np.sign(r)*np.minimum(abs(r),projection*SPAN) if np.any(u) else st+b
    v,cap=speed(q,o,goal)
    actual=np.sign(v)*np.minimum(abs(v*(1+.30*u[2:])),cap)
    return np.r_[q,actual],alpha,projection
def limits(o,goal):
    _,b=observe(o)
    st=np.array(o['estimated_q_dq'][:2]);r=goal-st;alpha=abs(b)/SPAN
    lo=np.minimum(np.maximum(alpha-.05,0),abs(r)/SPAN)
    hi=np.minimum(np.minimum(alpha+.05,.2),abs(r)/SPAN)
    return alpha,lo,hi,r
def stretch(q,v,o,goal):
    alpha,lo,hi,r=limits(o,goal)
    required=(q-o['estimated_q_dq'][:2])*np.sign(r)/SPAN
    pos=np.clip(required,lo,hi)
    point=np.array(o['estimated_q_dq'][:2])+pos*SPAN*np.sign(r)
    nv,cap=speed(point,o,goal)
    minV=np.sign(nv)*np.minimum(abs(nv)*.70,cap)
    maxV=np.sign(nv)*np.minimum(abs(nv)*1.30,cap)
    vel=np.clip(v,np.minimum(minV,maxV),np.maximum(minV,maxV))
    return required,point,vel,minV,maxV
def flat(row,key,v):
    for i,x in enumerate(v):row[key+str(i)]=x
def event_rows(p,arm,h,noise,split):
    rec=record(p);ev=events(p);out=[]
    for e in ev:
        if 'obs' not in e or e['obs']['phase']=='HOLD':continue
        o=e['obs'];d,b,actual=schedules(e,rec)
        if not d or b is None or actual is None:
            out.append(dict(run=p.name,arm=arm,h=h,noise=noise,split=split,site=e['site'],gate=e['gate'],status='unknown'))
            continue
        goal=np.array(d['goal']);q=np.array(o['estimated_q_dq'][:2])
        a,lo,hi,r=limits(o,goal)
        prop=e.get('proposal',{'kind':'B'})
        req=prop.get('kind')!='B'
        u,cap=target(o,prop)
        if 'h_sample' in e:u=np.asarray(e['h_sample']['sampled_action']);cap=u.copy()
        coded,raw,proj=decode(cap,o,goal)
        if prop['kind']=='position':tq=b[:2]+np.radians(prop['deg'])
        elif prop['kind']=='select':tq=np.array(next(c['target'] for c in o['candidates'] if c['label']==prop['label']))
        elif 'alpha' in prop:tq=q+np.sign(r)*np.minimum(abs(r),SPAN*prop['alpha'])
        else:tq=b[:2]
        nv,ceiling=speed(tq,o,goal)
        tv=np.sign(nv)*np.minimum(abs(nv*prop.get('scale',[1,1])),ceiling)
        if e['gate']=='certified' and d['active']:
            assert np.max(abs(np.r_[tq,tv]-actual[:4]))<1.e-8,(p.name,e['site'],tq,tv,actual,goal)
        if 'v_native' in e.get('expansion',{}):
            assert np.allclose(nv,e['expansion']['v_native'],rtol=0,atol=1e-9)
        need,point,vel,v0,v1=stretch(tq,tv,o,goal)
        gap=abs(tq-point)*DEG
        vgap=abs(tv-vel)*DEG
        err=np.max(abs(coded-np.r_[tq,tv]))
        status='exact'
        if e['gate']=='fallback_B' or not d['active']:status='rejected'
        elif max(gap)>1e-8:status='unreachable'
        elif err>1e-9:status='approx' if np.max(abs(u))>=1-1.e-10 else 'unknown'
        if prop['kind']=='B':assert np.max(abs(actual-b))<1.e-8
        row=dict(run=p.name,arm=arm,h=h,noise=noise,split=split,site=e['site'],phase=o['phase'],gate=e['gate'],
            requested=req,active=d['active'],applied=d['active'] and d['label']=='bl15_dq',label=d['label'],request=e['request'],
            source=e['source'],at=d['at'],start=d['started'],duration=actual[4],Bduration=b[4],reason=e.get('reason'),
            natural=e.get('expansion',{}).get('natural',[None]*5)[4] if 'expansion' in e else actual[4],
            status=status,error=err,clip=int((abs(raw-proj)>1e-10).sum()),terminal=int((abs(nv)<1e-12).sum()))
        for key,value in [('B',b[:4]*DEG),('goal',goal*DEG),('nom',a),('minus',a-lo),('plus',hi-a),('lo',lo),('hi',hi),
            ('remaining',r*DEG),('u',u),('need',need),('ask',raw),('proj',proj),('coded',coded*DEG),('target',np.r_[tq,tv]*DEG),
            ('activated',actual[:4]*DEG),('v70',v0*DEG),('v130',v1*DEG),('gap',gap),('vgap',vgap),
            ('cert',np.r_[tq,tv]*DEG if e['gate']=='certified' else [None]*4)]:flat(row,key,value)
        out.append(row)
    return out
def mapping(table):
    v=table[table.split=='train'].dropna(subset=['nom0','nom1'])
    y=[]
    grid=np.linspace(-.999,.999,1001)
    for row in v.itertuples():
        for i in range(2):
            a=getattr(row,'nom'+str(i));lo=getattr(row,'lo'+str(i));hi=getattr(row,'hi'+str(i))
            back=a-lo;forward=hi-a
            d=grid*np.where(grid>=0,forward,back)
            for tag,new in [('A',np.clip(.05*grid,-back,forward)),('B',d),('C',d*(.60+.4*abs(grid)))]:
                y.append(dict(run=row.run,site=row.site,axis=i,map=tag,negative=back,positive=forward,
                    unique=len(np.unique(new.round(10))),flat=np.mean(abs(np.diff(new))<1e-10),
                    middle_slope=100*(new[501]-new[499])/(grid[501]-grid[499]),
                    span=100*(new[-1]-new[0]),full=100*(hi-lo),zero=abs(new[500])))
    t=pd.DataFrame(y)
    assert np.max(t.zero)<1e-10
    t.to_csv(A/'mapping.csv',index=False)
    print(t.groupby('map')[['unique','flat','middle_slope','span','full']].mean())
def prob(mu,sigma,goal,r):
    l=np.arctanh(np.maximum(-1+1e-14,goal-r));u=np.arctanh(np.minimum(1-1e-14,goal+r))
    return np.prod(ndtr((u-mu)/sigma)-ndtr((l-mu)/sigma))
def targets(o,site):
    if site=='O1':
        yield 'MildO',dict(kind='expanded',scale=[1.05,1.05])
    if site=='R1':
        yield 'R17v',dict(kind='expanded',alpha=[.168,.198],scale=[1.05,.97])
        yield 'MildR',dict(kind='position',deg=[2.3,-2.2])
def cover(table):
    hs=pd.read_csv(A/'h_samples_146903.csv').set_index(['run','site'])
    cases=table[(table.split=='train') & table.site.isin(['O1','R1'])]
    out=[];traces={}
    for name,g in cases.groupby('run'):
        p=R/name;ev={e['site']:e for e in events(p)}
        z=dense(p) if m(p)['verified'] else None
        for site,r in g.set_index('site').iterrows():
            if r.status=='unknown':continue
            e=ev[site];o=e['obs'];q=np.array(o['estimated_q_dq'][:2]);_,b=observe(o)
            goal=np.radians([r.goal0,r.goal1])
            policy=hs.loc[(name,site)]
            u=np.array([policy['u'+str(i)] for i in range(4)])
            mu=np.array([policy['m'+str(i)] for i in range(4)])
            sd=np.array([policy['s'+str(i)] for i in range(4)])
            for label,action in targets(o,site):
                uu,_=target(o,action)
                if label=='MildR':qg=q+b+np.radians(action['deg'])
                elif label=='MildO':qg=q+b
                else:qg=q+np.sign(goal-q)*SPAN*action['alpha']
                vg=speed(qg,o,goal)[0]*action.get('scale',[1.,1.])
                want=np.r_[qg,vg]*DEG
                act=np.array([r['activated'+str(i)] for i in range(4)])
                coded=np.array([r['coded'+str(i)] for i in range(4)])
                diff=abs(act-want);dc=abs(coded-want)
                v=dict(run=name,site=site,h=r.h,noise=r.noise,goal=label,reward=policy.reward,adv=policy.adv,rtg=policy.rtg,
                    gate=r.gate,applied=r.applied,clip=r['clip'],udist=max(abs(uu-u)),qdist=max(diff[:2]),vdist=max(diff[2:]),
                    proj_q=max(dc[:2]),proj_v=max(dc[2:]),**{'u'+str(i):u[i] for i in range(4)})
                if label=='R17v':
                    v['signed_progress']=(uu@u)/(uu@uu)
                    v['mean_hip']=mu[0]
                    v['within_target_direction']=np.all(uu*u>0)
                for n,(tol,Q,V) in enumerate(zip([.05,.1,.20],[.25,.5,1],[.5,1,2]),1):
                    v[f'norm{n}']=v['udist']<=tol
                    v[f'prob{n}']=prob(mu,sd,uu,tol)
                    v[f'proj{n}']=v['proj_q']<=Q and v['proj_v']<=V
                    v[f'act{n}']=v['qdist']<=Q and v['vdist']<=V and r.applied
                if r.noise==0 and z is not None and (label=='R17v' or r.h=='D0'):
                    path=(R/'paired_R17v' if r.h=='D0' else result('direct_R17v_'+r.h)) if label=='R17v' else result('direct_Mild_D0')
                    if path:
                        if path not in traces:traces[path]=(dense(path),{e['site']:e for e in events(path)})
                        zz,ee=traces[path]
                        i=round((e['source']-z['t'][0])/.005);j=round((ee[site]['source']-zz['t'][0])/.005)
                        v['exact_prefix']=i==j and all(np.array_equal(z[k][:i+int(k!='cmd')],zz[k][:j+int(k!='cmd')]) for k in ['q','v','f','est','cmd'])
                        v['state_gap_deg']=norm(z['q'][i]-zz['q'][j])*DEG
                        dq=z['q'][i:i+100]-zz['q'][j:j+100]
                        v['move_500_deg']=rms(dq-dq[0])*DEG
                        v['q_500_deg']=rms(dq)*DEG
                out.append(v)
    sub=pd.DataFrame(out)
    sub.to_csv(A/'coverage.csv',index=False)
    print(sub.groupby('goal')[['udist','qdist','vdist']].min(),sub.groupby('goal')[[a+str(i) for a in ['norm','proj','act'] for i in (1,2,3)]].sum())
def initial():
    data=[]
    for i in range(1,257):
        p=R/f'htr_{i:04d}';j=read(p/'start.json')['job']
        data.extend(event_rows(p,'H',j['h'],j['noise'],'train'))
    for p,arm,h,noise,split in history():
        if split!='prior_probe' and not arm.startswith('F'):data.extend(event_rows(p,arm,h,noise,split))
    df=pd.DataFrame(data)
    df.to_csv(A/'events_history.csv',index=False)
    print(df.groupby(['split','arm','status']).size())
    mapping(df)
    cover(df)
if __name__=='__main__':
    if sys.argv[1]=='old':initial()
    elif sys.argv[1]=='coverage':cover(pd.read_csv(A/'events_history.csv'))
    else:
        df=pd.DataFrame([row for p,arm,h,noise,split in recent() if not (p/'fast.npz').exists() for row in event_rows(p,arm,h,noise,split)])
        df.to_csv(A/'events_new.csv',index=False)
