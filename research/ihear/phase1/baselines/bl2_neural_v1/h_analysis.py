"""Event-level integrity and reductions. Test data are read only with an explicit test argument."""
from analysis_n import *
from h_policy import EventPolicy,SCALE
import plots_n as plot

def derive(folder,include_test):
    paths=Path(folder)
    lh=[json.loads(x) for x in (P/'logs/h_ledger.jsonl').read_bytes().splitlines()]
    names=[x['end'] for x in lh if x.get('code')==0 and 'end' in x and (include_test or not x['end'].startswith('test_'))]
    rows=[];events=[];tick=[];updates=[]
    proto=read(P/'protocol/h_formal.json')
    for k,h in proto['files'].items():assert sha(k)==h
    assert len(set(names))==len(names)
    seen=[]
    for p in sorted(C.glob('h146903_*')):
        if 'pending' in p.name:continue
        d=read(p/'update.json')
        for k,h in read(p/'sha.json').items():assert sha(p/k)==h
        if not d.get('start'):
            updates.append({k:v for k,v in d.items() if not isinstance(v,list)})
            seen.extend(d['episodes'])
    assert len(updates)==32 and len(set(seen))==len(seen)==256
    assert set(seen)==set(n for n in names if n.startswith('htr_'))
    selected=read(P/'logs/hbest_256.json')['version']
    for n in sorted(names):
        j=read(R/n/'start.json')['job'];s=summary(n)
        assert j['hash']==sha(j['weights']) and j['arm']=='H' and s['dense']
        b=summary(base(j['h'],j['noise']) if j['split']=='train' else 'dev_B_'+j['h'] if j['split']=='dev'
                    else 'test_B_'+case_key(j['h'],j['noise']) if j['split']=='test' else 'off')
        item=dict(run=n,h=j['h'],noise=j['noise'],version=j['version'],split=j['split'],P0=s['verified'],
            selected=j['version']==selected,trial=int(n.split('_')[-1]) if j['split']=='train' else 0,
            Q0=False,Q5=False,Q10=False,**{k:v for k,v in s.items() if k.startswith('h_') and not isinstance(v,(list,dict))})
        rows.append(item)
        if s.get('no_action'):
            assert not s['verified']
            continue
        with np.load(R/n/'h_rollout.npz') as a:
            assert np.array_equal(a['observation'][1:],a['next_observation'][:-1]) and not a['next_observation'][-1].any()
            assert np.all(a['termination_status'][:-1]=='running') and a['termination_status'][-1]!='running'
            assert str(a['policy_version'])==j['hash'] and np.allclose(a['reward'],-a['constraint_costs'].sum(1))
            assert np.all(a['executed_delta'][~a['activated']]==0) and int(a['activated'].sum())==s['h_activated']
            if 'pulse' not in j:
                pi=EventPolicy(j['weights'],j.get('seed',0))
                assert np.array_equal(SCALE,pi.scale)
                for k,v in zip(['mu','latent','sampled_action','logp'],zip(*(pi.draw(x,j.get('stochastic',False)) for x in a['observation']))):
                    assert np.array_equal(a[k],np.array(v)),(n,k)
            if s['verified']:
                ph=s['phases']
                assert abs(a['dt'].sum()-ph['TASK']['time'])<1.e-7
                assert s['dwell']['continuous']>=.5-1.e-10
                assert s['counts']['native']==20*s['counts']['receipts']==20*ph['TASK']['n']
                assert frozen.compare(ph,b['phases'])==s['quality']
                item.update({k:s['quality'][k] for k in [*Q,'gain']},mean_gain=gain(ph['TASK']['fmean'],b['phases']['TASK']['fmean']),
                    return_gain=s['return_gain'],moment_gain=gain(ph['TASK']['jm'],b['phases']['TASK']['jm']),
                    hold_s=ph['HOLD']['time'],violations='|'.join(s['quality']['violations5']))
            else:assert a['constraint_costs'][-1,-1]==8.
            e=read(R/n/'events.json')['events']
            mapping={q['request']:q for q in e}
            assert not any('h_sample' in q for q in e if q['site'].startswith('H'))
            item['missing']=len(s['missing'])
            item['hold_events']=sum(q['site'].startswith('H') for q in e)
            for i,r in enumerate(a['request']):
                u=mapping[int(r)]
                assert u['site']==a['site'][i] and u['gate']==a['gate'][i]
                dv=np.degrees(a['executed_delta'][i])
                ev=dict(run=n,split=j['split'],version=j['version'],h=j['h'],noise=j['noise'],site=u['site'],phase=u['obs']['phase'],
                      request=r,source=u['source'],gate=u['gate'],activated=a['activated'][i],actor_us=a['actor_us'][i],
                      admit_ms=u.get('admit_ms'),hook_ms=u['hook_ms'],dt=a['dt'][i],reward=a['reward'][i],
                      clipped=a['alpha_clipped'][i].any(),dqH=dv[0],dqK=dv[1],dvH=dv[2],dvK=dv[3],
                      dvH_independent=np.degrees(a['independent_velocity_delta'][i,0]),
                      dvK_independent=np.degrees(a['independent_velocity_delta'][i,1]),
                      reason=u.get('reason','')[:160])
                events.append(ev)
    df=pd.DataFrame(rows);event=pd.DataFrame(events);c=pd.DataFrame(updates)
    for k,d in [('h_runs',df),('h_events',event),('h_updates',c)]:d.to_csv(paths/(k+'.csv'),index=False,encoding='utf-8-sig')
    for split,sub in df.groupby('split'):
        print(split,len(sub),sub.P0.sum(),sub.Q5.sum(),sub.h_steps.sum(),sub.h_activated.sum(),sub.missing.sum())
    if include_test:
        assert len(df[df.split=='test'])==12
        assert all(sha(k)==h for k,h in read(P/'protocol/frozen.json')['files'].items())
    print('PASS event-level integrity')
    return df,event,c
def charts(df,event,ck,folder):
    plot.OUT=Path(folder);plot.OUT.mkdir(parents=True,exist_ok=True)
    tr=df[df.split=='train'].sort_values('trial');dev=df[df.split=='dev']
    f,ax=plot.grid(3,2,'H 高层残差的独立诊断','单种子 146903 · 实线为训练近 24 次的均值，圆点为三人开发复评。HOLD 无独立动作。拒绝记录保留在环境中。')
    for a,k,t in zip(ax.flat,['h_reward','Q5','gain','return_gain','active','moment_gain'],
        ['回报','Q5 通过率 (%)','累计力降幅 (%)','回程均力降幅 (%)','请求实际激活率 (%)','累计矩降幅 (%)']):
        def vec(v):
            if k=='active':return v.h_activated/v.h_steps*100
            return v[k].astype(float)*(100 if k=='Q5' else 1)
        x=vec(tr).rolling(24,min_periods=4).mean()
        a.plot(tr.trial,x,color=plot.color('H'),lw=1.65)
        y=vec(dev).groupby(dev.version).mean()
        a.scatter(y.index,y,c='#187b82',s=34,edgecolors='white',zorder=5)
        a.set_title(t);a.set_xlabel('H 训练任务数')
        if k in ['Q5','active']:a.set_ylim(-3,104)
    plot.save(f,'h_learning')
    if (df.split=='test').any():
        e=event[event.split=='test'].copy()
        e['pos']=e.site.map(lambda t:100*int(t[0]=='R')+int(t[1:]))
        x=e.groupby('pos').agg(site=('site','first'),N=('run','size'),A=('activated','sum'))
        f,ax=plot.grid(2,2,'H 的事件提案和实际激活','独立验证 · O 为去程，R 为回程，编号按相内规划事件排序。散点为相对同状态 B 的已激活修正，拒绝记录计零。')
        ind=np.arange(len(x));a=ax[0,0]
        a.bar(ind,x.N,color='#c0cdd6',label='决策数');a.bar(ind,x.A,color=plot.color('H'),label='激活数')
        a.set_title('各规划位置的请求与激活');a.legend(ncol=2)
        for a,keys,t in zip(list(ax.flat)[1:],[['dqH','dqK'],['dvH','dvK'],['dvH_independent','dvK_independent']],
                            ['位置修正 (°)','通行末速总变化 (°/s)','其中独立末速修正 (°/s)']):
            for i,k in enumerate(keys):
                a.scatter([list(x.index).index(q)+.16*(i-.5) for q in e.pos],e[k],s=13,alpha=.55,label=['髋','膝'][i])
            a.set_title(t);a.legend(ncol=2);a.axhline(0,color='#8296a6',lw=.7)
        for a in ax.flat:a.set_xticks(ind,x.site,rotation=35,fontsize=8)
        plot.save(f,'h_events')
if __name__=='__main__':
    tab=derive(sys.argv[1],'test' in sys.argv[3:])
    charts(*tab,sys.argv[2])
