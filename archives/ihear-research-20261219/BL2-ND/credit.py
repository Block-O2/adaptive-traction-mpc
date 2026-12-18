"""Identical-prefix interventions, no optimization. Positive differences are improvements."""
from outcomes import *
from train_audit import state,torch,ppo,networks
import collections
def queues():return {k:read(P/(k+'.json')) for k in ['forkB','forknet']}
from functools import lru_cache
@lru_cache(2)
def critic(kind):
    if kind=='H':return state(146903,64)[1],SCALE
    return state(74021,320)[1],networks.scales()
def timing(p,k,site):
    with np.load(p/('action.npz' if k=='F' else 'h_rollout.npz')) as r:
        idx=int(site) if k=='F' else int(np.flatnonzero(r['site']==site)[0])
        return idx,r['first'],r['observation']
def prefix(z,i):
    digest=hashlib.sha256()
    for key in ['t','q','v','f','mom','est','cmd','beta','ref','dqref']:
        x=z[key][:i+int(key not in ['cmd','ref','dqref'])]
        digest.update(x.tobytes())
    return digest.hexdigest()
def payoff(r,v,kind):
    if kind=='H':return r[::-1].cumsum()[::-1]-v
    return ppo.gae(r,v,np.arange(len(r))==len(r)-1)
@lru_cache(10)
def assess(p,k,site):
    z=dense(p)
    s=m(p);assert s['verified']
    base=m(R/'off')['phases']
    c,div=full_costs(p,z,base,s['phases'],record(p),k)
    assert div==1
    idx,ids,obs=timing(p,k,site)
    cc=np.add.reduceat(c,ids,axis=0)
    t=ids[idx];ph=z['phase'][t]
    rew=-cc.sum(1)
    late=rew+cc[:,3:5].sum(1);late[-1]-=cc[:,3:5].sum()
    assert abs(np.sum(rew-late))<1.e-9
    net,scale=critic(k)
    with torch.no_grad():v=net(torch.from_numpy(np.clip(obs/scale,-8.,8.))).flatten().numpy().astype(float)
    gae=payoff(rew,v,k);term=payoff(late,v,k)
    sig=prefix(z,t)
    last=np.flatnonzero(z['phase']==ph)[-1]+1
    stop=ids[idx+1] if idx+1<len(ids) else len(c)
    if k=='F':
        with np.load(p/'fast.npz') as r:
            accepted='|'.join(r['gate'][t:stop])
            act=norm(r['actual'][t]-r['b6'][t])
    else:
        with np.load(p/'h_rollout.npz') as r:
            accepted=r['gate'][idx]
            act=norm(r['executed_delta'][idx])
    data=dict(prefix=sig,obs=hashlib.sha256(obs[idx].tobytes()).hexdigest(),tick=t,phase=ph,
        first_gate=accepted,applied=act,sec=t*.005,remaining_decisions=len(rew)-idx,full=rew.sum(),rtg=rew[idx:].sum(),
        v=v[idx],gae=gae[idx],term=late[idx:].sum(),term_gae=term[idx],paid_before=rew[:idx].sum(),
        past_mean=-cc[:idx,3].sum(),past_phase=-cc[:idx,4].sum(),past_other=-cc[:idx,[0,1,2,5,6,7,8,9,10]].sum(),
        T=s['phases']['TASK']['time'],Q5=gates.compare(s['phases'],base)['Q5'])
    for w,end in [('100',t+20),('500',t+100),('next',stop),('stage',last),('rest',len(c))]:
        end=min(end,len(c));sl=slice(t,end)
        sub=c[sl].sum(0)
        data.update({w+'_jf':sub[0]*base['TASK']['jf'],w+'_jm':sub[1]/.12*base['TASK']['jm'],
            w+'_cost':sub.sum(),w+'_physical':sub.sum()-sub[8],w+'_time':z['dt'][sl].sum(),w+'_cross':end>last,
            w+'_qH':np.degrees(z['q'][end-1,0]),w+'_qK':np.degrees(z['q'][end-1,1])})
    return data
def sign(x):return 0 if abs(x)<=1e-9 else int(np.sign(x))
def run():
    results=[];missing=[];raw=[]
    groups=queues()
    for tail in ['B','net']:
        jobs=groups['fork'+tail]
        if tail=='B':jobs['force_R17v_D0']=dict(kind='H',site='R1',act='good')
        else:jobs['H_D0']=dict(kind='H',site='O1',act='net')
        for name,j in jobs.items():
            if j['act']=='zero':continue
            k=j['kind'];site=j['site'];idx=j.get('index',site)
            p=result(name)
            ctrl=(R/('zero' if k=='F' else 'h_zero')) if tail=='B' else result(f'{k.lower()}_{site}_zero_net')
            if not p or not ctrl:continue
            who=dict(run=name,kind=k,site=site,act=j['act'],tail=tail,control=ctrl.name)
            if not (m(p)['verified'] and m(ctrl)['verified']):
                missing.append(dict(**who,cause='not P0'));continue
            x,y=assess(p,k,idx),assess(ctrl,k,idx)
            raw.append(dict(**who,**x));raw.append(dict(**(who|dict(run=ctrl.name,act='zero')),**y))
            if not all(x[k]==y[k] for k in ['prefix','tick','phase','obs']):
                missing.append(dict(**who,cause='prefix mismatch'));continue
            assert abs(x['v']-y['v'])<1e-6
            row=dict(**who,**{k:x[k] for k in ('prefix','phase','tick','sec','remaining_decisions','Q5','first_gate','applied')},
                     baseline_Q5=y['Q5'],v=y['v'],v_error_zero=y['v']-y['rtg'],v_error_act=x['v']-x['rtg'])
            for key in ('full','rtg','gae','term','term_gae','paid_before','past_mean','past_phase','past_other','T'):
                row[key]=x[key]-y[key]
            assert abs(row['full']-row['term'])<1e-9 and abs(row['past_other'])<1e-8
            assert abs(row['full']-row['rtg']-row['paid_before'])<1.e-9
            for w in ('100','500','next','stage','rest'):
                for key in ['jf','jm','cost','physical','time','qH','qK']:
                    q=w+'_'+key;row[q]=y[q]-x[q]
                row[w+'_cross']=x[w+'_cross'] or y[w+'_cross']
            for a,b in [('100_jf','rest_jf'),('500_jf','rest_jf'),('next_jf','rest_jf'),('stage_jf','rest_jf'),('500_cost','full'),('rtg','full'),('gae','full'),('term_gae','full')]:
                row['reverse_'+a]=sign(row[a])*sign(row[b])==-1
            results.append(row)
    table=pd.DataFrame(results)
    pd.DataFrame(missing,columns=['run','kind','site','act','tail','control','cause']).to_csv(A/'unpaired.csv',index=False)
    print('omissions',missing)
    table.to_csv(A/'forks.csv',index=False)
    pd.DataFrame(raw).drop_duplicates().to_csv(A/'absolute_forks.csv',index=False)
    if not table.empty:
        print(table.groupby(['kind','tail'])[[k for k in table if k.startswith('reverse')]].sum().to_string())
        print(table.loc[table.act.isin(['good','bad'])|table.reverse_rtg,['run','500_jf','rest_jf','full','rtg','gae','term_gae','past_mean','past_phase']].round(9).to_string())
if __name__=='__main__':run()
