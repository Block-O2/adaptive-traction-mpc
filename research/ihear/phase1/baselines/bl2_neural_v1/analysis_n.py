"""Offline, paired and trace-based analyses. No policy or simulator is modified here."""
from study import *
import collections,pandas as pd,gzip
sys.path.insert(0,str(A))
import metrics15 as frozen
from infer_n import Policy
Q=['Q0','Q5','Q10']
KEYS=['jf','jm','fmean','mmean','time','fpeak','mpeak','fr','frpeak','j','jp','track','trackpeak','a','ap','v','vp']
def flatten(phase,keys=KEYS):
    z={}
    for k in keys:
        v=phase[k]
        if isinstance(v,list):z[k+'_H'],z[k+'_K']=v
        else:z[k]=v
    return z
def gain(x,b):return 100*(1-x/b)
def group(j,n):
    split=j['split']
    if split=='train':
        tag=base(j['h'],j['noise'])
    elif split=='test':tag='test_B_'+case_key(j['h'],j['noise'])
    elif split=='dev':tag='dev_B_'+j['h']
    elif split in ('qual','recheck'):tag='off'
    else:tag=n
    return dict(run=n,split=split,h=j['h'],noise=j['noise'],control=j['arm'],base=tag,
                seed=j.get('train_seed',0),version=j.get('version',0),
                trial=int(n.split('_')[-1]) if split=='train' else 0)
def physical(a,b):
    t=(a['time']-b['time'])*(a['fmean']+b['fmean'])/2
    f=(a['fmean']-b['fmean'])*(a['time']+b['time'])/2
    assert abs(t+f-a['jf']+b['jf'])<1e-7
    return dict(**flatten(a),gain=gain(a['jf'],b['jf']),mean_gain=gain(a['fmean'],b['fmean']),
                moment_gain=gain(a['jm'],b['jm']),delta_t=a['time']-b['time'],time_term=t,mean_term=f)
def trace(n):
    with np.load(R/n/'native/trace.npz') as z:
        ix=np.flatnonzero(z['stage']=='TASK')
        v=z['evaluation_only_human_state_rad_rad_s'][ix,2:]
        t=z['time_s'][ix];dt=np.diff(t)
        acc=np.diff(v,axis=0)/dt[:,None]
        jerk=np.diff(acc,axis=0)/(.5*(dt[1:]+dt[:-1]))[:,None]
        ix=ix[:-1]
        return dict(t=t[:-1]-t[0],dt=dt,phase=z['task_phase'][ix],q=np.degrees(z['evaluation_only_human_state_rad_rad_s'][ix,:2]),
            ref=np.degrees(z['reference_q_rad'][ix]),v=np.degrees(v[:-1]),a=acc,
            j=np.vstack([np.zeros(2),jerk]),f=np.linalg.norm(z['physical_cuff_force_world_n'][ix],axis=1),
            m=np.linalg.norm(z['physical_cuff_moment_world_nm'][ix],axis=1),cmd=z['cr12_actuator_command_nm'][ix])
def progress(q):
    return 100*(q-[5.,10.])/[115.,110.]
def commissioning(n,b):
    case=read(R/n/'start.json')['case']
    match=case==read(R/b/'start.json')['case']
    cols=('time_s stage evaluation_only_human_state_rad_rad_s estimated_human_state_rad_rad_s '
          'cr12_q_rad cr12_dq_rad_s physical_cuff_force_world_n physical_cuff_moment_world_nm '
          'task_beta').split()
    def digest(tag):
        h=hashlib.sha256()
        with np.load(R/tag/'native/trace.npz') as z:
            t=np.flatnonzero(z['stage']=='TASK')[0]
            for k in cols+['cr12_actuator_command_nm']:
                a=np.ascontiguousarray(z[k][:t+int(k!='cr12_actuator_command_nm')])
                if a.dtype.kind=='U':h.update(js(a.tolist()).encode())
                else:h.update(a.tobytes())
        return int(t),h.hexdigest()
    a=digest(n);base_hash=digest(b)
    return dict(same_case=match,before_task=a[0],prefix_hash=a[1],base_prefix=base_hash[1],
                equal_prefix=a==base_hash)
def rms(x):return float(np.sqrt(np.mean(x**2)))
def contour(q,phase):
    p=progress(q)
    if phase=='RETURN':p=100-p
    first=np.flatnonzero(np.r_[True,np.diff(np.maximum.accumulate(p.mean(1)))>0])
    level=p.mean(1)[first]
    if not len(level) or level[0]>10 or level[-1]<90:return np.full(81,np.nan)
    # Interpolate across the actual first crossing, including intervals after a reversal.
    x=np.arange(10.,91.)
    ix=first[np.searchsorted(level,x)]
    prior=np.maximum(ix-1,0)
    now=p.mean(1)
    u=(x-now[prior])/np.maximum(1.e-12,now[ix]-now[prior])
    delta=p[:,0]-p[:,1]
    return delta[prior]+u*(delta[ix]-delta[prior])
def reach(n,base_name):
    z=trace(n)
    b=trace(base_name)
    def resample(a):
        return np.array([np.interp(np.linspace(0,len(a)-1,501),np.arange(len(a)),y) for y in a.T]).T
    neural=(R/n/'fast.npz').exists()
    if neural:
        with np.load(R/n/'fast.npz') as f,np.load(R/n/'action.npz') as a:
            gates=f['gate'];executed=f['executed'];req=f['projected'];actual=f['actual']-f['b6']
            policy=a['sampled_action'][f['applied_index']]
            bound=np.deg2rad(.25*np.array([300./180.,600./140.]))
            decoded=a['decoded'][f['applied_index']]/bound
    for ph in [*PH,'TASK']:
        scope=lambda d:d['phase']==ph if ph!='TASK' else np.ones(len(d['t']),bool)
        ix=scope(z);ib=scope(b)
        r={'phase':ph}
        if ph!='TASK':
            q,ref,v=[resample(z[k][ix]) for k in ['q','ref','v']]
            qb,rfb,vb=[resample(b[k][ib]) for k in ['q','ref','v']]
            pdiff=progress(q)-progress(qb)
            r.update(coordinate_rms=rms(pdiff[:,0]-pdiff[:,1]),
                     coordinate_max=np.max(abs(pdiff[:,0]-pdiff[:,1])))
            if ph!='HOLD':
                d=contour(z['q'][ix],ph)-contour(b['q'][ib],ph)
                r.update(path_rms=rms(d),path_peak=np.max(abs(d)),path_avg=np.mean(d))
            for k,a in [('q',q-qb),('ref',ref-rfb),('track',q-ref-qb+rfb),('speed',v-vb),
                        ('last_track',(q-ref)[400:]),('last_speed',v[400:])]:
                for i,axis in enumerate('HK'):r[k+'_'+axis]=rms(a[:,i])
        if neural:
            ng=gates[ix]
            r.update(samples=len(ng),accepted=np.mean(ng=='accepted'),tracking=np.mean(ng=='tracking'),
                     clearance=np.mean(ng=='clearance'),actual_fraction=np.mean(np.max(abs(actual[ix]),axis=1)>1.e-9),
                     saturation=np.mean(np.max(abs(policy[ix]),axis=1)>.95))
            for k,a in [('policy',policy[ix]),('decoded',decoded[ix]),('request',req[ix]/bound),('allowed',executed[ix]/bound)]:
                r[k]=rms(a)
                for i,axis in enumerate('HK'):r[k+'_'+axis]=rms(a[:,i])
        yield r
def mechanism(n):
    z=trace(n)
    neural=(R/n/'fast.npz').exists()
    if neural:
        with np.load(R/n/'fast.npz') as f:u=dict(f)
    for phase in ['TASK',*PH]:
        mask=z['phase']==phase if phase!='TASK' else np.ones(len(z['t']),bool)
        q=z['q'][mask];v=z['v'][mask]
        prog=progress(q)
        if phase=='RETURN':prog=100-prog
        diff=prog[:,0]-prog[:,1]
        r=dict(phase=phase,coord=diff.mean(),abs_coord=abs(diff).mean(),coord_peak=abs(diff).max())
        for i,name in enumerate('HK'):
            r.update({name+'_'+k:val for k,val in dict(start=q[0,i],end=q[-1,i],
                lastspeed=v[-1,i],speed_mid=abs(v[int(.4*len(v)):int(.8*len(v)),i]).mean(),
                speed_end=abs(v[int(.8*len(v)):,i]).mean(),rms_acc=rms(z['a'][mask,i])).items()})
        if neural:
            tau=u['nominal_tau'][mask];d=u['fused'][mask]-tau
            six=u['actual'][mask]-u['b6'][mask]
            norm=np.linalg.norm(d,axis=1)
            active=norm>1e-9
            signed=np.sum(d*tau,axis=1)
            r.update(accepted=np.mean(u['gate'][mask]=='accepted'),changed=np.mean(np.max(abs(six),axis=1)>1e-9),
                 nonzero=np.mean(active),opposing=np.mean(signed[active]<0) if active.any() else np.nan,
                 delta_rms=rms(d),relative_rms=rms(d)/max(1e-12,rms(tau)),command_rms=rms(six),
                 nominal6_rms=rms(u['b6'][mask]),projected_fraction=np.mean(u['filter_status'][mask]!='SAFE_UNCHANGED'),
                 dqH=rms(np.degrees(u['executed'][mask,0])),dqK=rms(np.degrees(u['executed'][mask,1])),
                 max6=np.max(abs(six)),filter_peak=np.max(abs(u['filter_change'][mask])),
                 **{'gate_'+str(g):int(np.sum(u['gate'][mask]==g)) for g in np.unique(u['gate'])})
        yield r
def pair_sensitivity(n,n2,w):
    # Matched phase/time samples are used only to probe the already frozen deterministic output.
    def get(tag):
        with np.load(R/tag/'fast.npz') as u,np.load(R/tag/'action.npz') as a:
            return a['observation'],a['sampled_action'],u['phase'][a['first']]
    x,y,p=get(n);x2,y2,p2=get(n2)
    pi=Policy(w,0)
    for ph in PH:
        l=min((p==ph).sum(),(p2==ph).sum())
        left=x[p==ph][:l];right=x2[p2==ph][:l]
        raw=y[p==ph][:l]
        out={'run':n,'other':n2,'phase':ph,'pairs':l,'observed':rms(raw-y2[p2==ph][:l])}
        for field,idx in [('cuff',np.s_[16:28]),('nominal',np.s_[36:38]),('estimated',np.r_[0:4,32:36,43:45])]:
            swapped=left.copy()
            swapped[:,idx]=right[:,idx]
            out[field]=rms(np.tanh([pi.mean(r) for r in swapped])-raw)
        yield out

def times(n):
    with gzip.open(R/n/'native/runtime_artifacts.json.gz','rb') as f:
        raw=json.load(f)
    rows=raw['wall_physics']['command_receipts']
    start=next(r['time_s'] for r in raw['trace'] if r['stage']=='TASK')
    applied=[r for r in rows if r['applied'] and r['native_steps']>0 and r['start_physics_s']>=start-1e-9]
    captures=np.array([r['source_capture_ns'] for r in applied])
    out=dict(sensor_to_apply=(np.array([r['apply_ns'] for r in applied])-captures)/1e3,
             cycle=np.diff(captures)/1e3,
             request_age=np.array([(r['activation_ns']-r['sensor_capture_ns'])/1e3 for r in raw['requests']
                       if r['stage']=='TASK' and r.get('activation_ns')]))
    if (R/n/'fast.npz').exists():
        with np.load(R/n/'fast.npz') as u:
            for k in ['actor','allocator','filter','nominal','supervisor','blend','write','interval']:
                out[k]=u[k][::2] if k=='actor' else u[k]
    return out
def front(m):
    a=np.array(m)
    return [not np.any(np.all(a>=x,axis=1)&np.any(a>x,axis=1)) for x in a]
def collect(folder,include_test=False):
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=False)
    ledger=[json.loads(line) for line in (P/'logs/ledger.jsonl').read_bytes().splitlines()]
    # H has its own event-level learner, budget and ledger. Merge its development and validation pairs only.
    if (P/'logs/h_ledger.jsonl').exists():
        ledger.extend(x for x in (json.loads(line) for line in (P/'logs/h_ledger.jsonl').read_bytes().splitlines())
            if x.get('end','').startswith(('hdev_','test_H_','h_zero','h_plus','h_minus','h_initial')))
    rows=[];stages=[];quality=[];mech=[];motion=[];matching=[];errors=[];curves=[];sens=[];timesets=collections.defaultdict(list)
    seen=set()
    frozen_test=read(P/'protocol/frozen.json') if include_test else None
    eligible={w['train_seed']:w['version'] for w in frozen_test['selection'].values()} if include_test else {}
    h_best=(frozen_test['high'] if include_test else read(P/'logs/hbest_256.json') if (P/'logs/hbest_256.json').exists() else {}).get('version')
    if not include_test:
        for s in SEEDS:
            candidates=list((P/'logs').glob(f'best_{s}_*.json'))
            if candidates:
                best=max(candidates,key=lambda p:int(p.stem.split('_')[-1]))
                eligible[s]=read(best)['version']
    for line in ledger:
        if 'end' not in line or line['code']!=0:continue
        n=line['end']
        if n in seen:raise RuntimeError(n)
        seen.add(n)
        if n.startswith('test_') and not include_test:continue
        j=read(R/n/'start.json')['job'];s=summary(n)
        key=group(j,n)
        split=j['split']
        arm=j['arm'] if j['arm']!='F' else 'F'+str(key['seed'])
        selected=j['arm']!='F' or key['version']==eligible.get(key['seed'])
        if j['arm']=='H':selected=key['version']==h_best and split in ('dev','test')
        key.update(arm=arm,selected=selected)
        row=dict(**key,status=s['status'],P0=s['verified'],Q0=False,Q5=False,Q10=False,
                 reason=s.get('reason'),host_time=s['wall'],disk_dense=s['dense'],hold_s=s['dwell']['continuous'])
        if 'reward' in s:
            row.update(reward=s['reward'],accepted=s['accepted'],changed=s['changed'],samples=s['samples'],
                actH=s['action_rms'][0],actK=s['action_rms'][1],dH=s['delta_rms_deg'][0],dK=s['delta_rms_deg'][1],
                **{'cost_'+k:v for k,v in s['costs'].items()})
        rows.append(row)
        if not s['verified']:
            errors.append(row)
            continue
        ph=s['phases']
        row.update(flatten(ph['TASK']),retF=ph['RETURN']['fmean'],holdF=ph['HOLD']['fmean'],outF=ph['OUTBOUND']['fmean'])
        b=summary(key['base'])
        if not b['verified']:continue
        bv=b['phases']
        compare=frozen.compare(ph,bv)
        for k in Q:row[k]=compare[k]
        row['violations5']='|'.join(compare['violations5'])
        for phase in ['TASK',*PH]:
            stats=physical(ph[phase],bv[phase])
            if phase=='TASK':row.update(stats)
            stages.append(dict(**key,phase=phase,**stats))
        row['return_gain']=gain(row['retF'],bv['RETURN']['fmean'])
        base_vals=flatten(bv['TASK'],frozen.QUALITY+['fmean'])
        rel={k:100*(row[k]/v-1) for k,v in base_vals.items()}
        row['worst_Q5']=max([v-(0. if k=='fmean' else 5.) for k,v in rel.items()]+[0.])
        quality.append(dict(**key,**rel))
        if split in ('dev','test','qual','recheck'):
            matching.append(dict(**key,**commissioning(n,key['base'])))
            motion.extend(dict(**key,**r) for r in reach(n,key['base']))
        if split in ('dev','test'):
            mech.extend(dict(**key,**r) for r in mechanism(n))
            if split=='test' or not include_test and split=='dev' and selected:
                for k,v in times(n).items():timesets[(arm,k)].append(v)
            if split=='test' and j['arm']=='F' and j['noise']==TESTSEEDS[0]:
                n2='test_'+arm+'_'+case_key(j['h'],TESTSEEDS[1])
                if summary(n2)['verified']:
                    sens.extend(pair_sensitivity(n,n2,j['weights']))
    for file in sorted(C.glob('s*/update.json')):
        d=read(file)
        if not d.get('start'):
            curves.append({k:v for k,v in d.items() if not isinstance(v,list)}|
                dict(q05=d['adv_quantiles'][1],q50=d['adv_quantiles'][2],q95=d['adv_quantiles'][3],
                     sigmaH=np.exp(d['logstd'][0]),sigmaK=np.exp(d['logstd'][1])))
    df=pd.DataFrame(rows)
    panel=[];paired=[];clocks=[];dist={}
    for (arm,k),xs in timesets.items():
        x=np.concatenate(xs)
        dist[arm+'_'+k]=x
        clocks.append(dict(arm=arm,component=k,n=len(x),mean=x.mean(),median=np.median(x),
             p95=np.percentile(x,95),p99=np.percentile(x,99),maximum=x.max(),over5ms=np.mean(x>5000)))
    np.savez_compressed(folder/'timing_us.npz',**dist)
    for split in ['dev','test']:
        g=df[(df.split==split)&df.selected]
        if g.empty:continue
        for arm,a in g.groupby('arm'):
            ok=a[a.P0]
            panel.append(dict(split=split,arm=arm,N=len(a),P0=int(a.P0.sum()),**{q:int(a[q].sum()) for q in Q},
                **{k:ok.groupby('h')[k].mean().mean() for k in [*flatten(summary('off')['phases']['TASK']),
                    'outF','holdF','retF','gain','mean_gain','return_gain','moment_gain','time_term','mean_term','worst_Q5']}))
        for arm in g.arm.unique():
            if not arm.startswith('F') and arm!='H':continue
            for control in ARMS+(['H'] if arm!='H' else []):
                if control not in g.arm.unique():continue
                for _,a in g[g.arm==arm].iterrows():
                    y=g[(g.arm==control)&(g.h==a.h)&(g.noise==a.noise)].iloc[0]
                    if a.P0 and y.P0:
                        paired.append(dict(split=split,h=a.h,noise=a.noise,arm=arm,control=control,bothQ5=a.Q5 and y.Q5,
                            **{k:gain(a[k],y[k]) for k in ('jf','jm','fmean','retF','time')}))
    tab=pd.DataFrame(panel)
    if len(tab):
        for c in ('front','front_JM'):tab[c]=pd.Series(pd.NA,index=tab.index,dtype='boolean')
        for split in tab.split.unique():
            ix=(tab.split==split)&(tab.P0==tab.N)
            use=tab.loc[ix,['gain','mean_gain','return_gain','worst_Q5','moment_gain']].copy()
            use.worst_Q5*=-1.
            tab.loc[ix,'front']=front(use.iloc[:,:4])
            tab.loc[ix,'front_JM']=front(use)
    if include_test:
        assert set(df.loc[df.split=='test','run'])==set(frozen_test['jobs'])
        assert all(sha(f)==h for f,h in frozen_test['files'].items())
    for name,records in dict(runs=rows,stages=stages,quality=quality,controls=mech,reach=motion,matching=matching,checkpoints=curves,
            failure=errors,runtime=clocks,comparisons=paired,sensitivity=sens,panel=tab).items():
        pd.DataFrame(records).to_csv(folder/(name+'.csv'),index=False,encoding='utf-8-sig')
    print(tab.to_string(index=False) if len(tab) else 'partial',len(df),len(errors))
if __name__=='__main__':collect(sys.argv[1],'test' in sys.argv[2:])
