"""Closed-session proof. Only load local, trusted pickle evidence after hashing it."""
from records import *
from collections import Counter
keys='receipt_index parent command_torque_nm validation_state validation_model_version validation_reference_q_rad validation_reference_dq_rad_s reference_version selected_command_force_total_n selected_command_moment_total_nm lease_sha lease_id task_phase stage1g_reference_acceleration_rad_s2 model_version'
def regression(d):
    target=('B' if len(d.parts)>2 else d.tag[0])+'03'
    p=FROZEN/'runs'/target
    raw=FROZEN/'raw'/target
    end=read(p/'repetitions.json')[-1]['k']
    assert d.done[1 if target[0]!='A' else 0]['k']==end
    x=np.load(p/'physical.npy')
    front=np.load(d.p/'front.npz')['data']
    equal(front,np.load(p/'front.npz')['data'],'prefix')
    equal(np.load(d.p/'origin_node.npy'),x[0],'origin')
    h=hashlib.sha256(front.tobytes())
    base=read(p/'D_TRACE.json');cl=rows(p/'clock.csv')
    pred=np.load(p/'prediction.npz')['data']
    pre=read(p/'prewrite.json');hist=read(p/'history_windows.json')
    for v in d.blocks:
        a=v['k']
        if a>end:break
        with open(d.p/'segments'/v['file'],'rb') as f:z=pickle.load(f)
        b=min(a+len(z['frame']),end)
        ph=z['x'][:(b-a)*20,:37]
        equal(ph,x[1+a*20:1+b*20],(target,'physical',a))
        h.update(ph.tobytes())
        if b>a:
            equal(np.array(z['pred'][:b-a]),pred[a:b],'prediction')
            assert simple(z['guard'][:b-a])==pre[a:b] and simple(z['history_window'][:b-a])==hist[a:b],a
        for i,t in enumerate(simple(z['trace']),a):
            if i>end:break
            for k,u in base[i].items():
                if k!='capture':assert t[k]==u,(i,k,t[k],u)
            row=z['clock'][i-a]
            for k,u in cl[i].items():assert str(row[k])==u,(i,k,u,row[k])
    assert h.hexdigest()==read(FROZEN/'checks'/(target+'_continuity.json'))['physics_sha']
    for i,(v,w) in enumerate(zip(d.lists('command_receipts',P,P+end+1),read(p/'receipts.json'),strict=True)):
        assert part(v,keys)==part(w,keys),i
    assert v['native_steps']==(20 if len(d.parts)>2 else 0) and w['native_steps']==0
    flds='k source idx phase kind origin digest source_s fork_s'
    assert [part(r,flds) for r in d.plans if int(r['k'])<end]==[part(r,flds) for r in plan_list(p)]
    exclude=set('plan_marks solve_ms bat_ns start_ns selection_ns origin_host_ns proof_ms origin_capture_ns'.split())
    m=read(raw/'planning.json')
    for j,(a,b) in enumerate(zip(m,read(d.raw/'planning.json'))):
        for k,val in a.items():
            if k not in exclude:assert val==b[k],(j,k)
    assert j+1==len(m)
    sizes={}
    for typ in ('candidates','schedules'):
        name=typ+'.jsonl.gz'
        with gzip.open(raw/name,'rb') as lf,gzip.open(d.raw/name,'rb') as rf:
            for nr,ln in enumerate(lf,1):assert ln==rf.readline(),(typ,nr)
            if len(d.parts)<=2:assert not rf.readline()
            sizes[typ]=nr
    return dict(anchor=target,raw_sha256=h.hexdigest(),end_k=end,matched_trace_clock=end+1,matched_receipts=end+1,
                predictions_prewrite_history=end,mpc=len(m),last_ack_steps=[w['native_steps'],v['native_steps']],**sizes)

def verify(d):
    reg=regression(d)
    e=d.get('shutdown');n=d.parts[-1][-1];count=len(d.parts);total=S+20*n
    assert e['status']=='COMPLETE' and (d.p/'exit').read_text().strip()=='0'
    assert all(e[k] for k in 'closed reaped lane_closed executor_closed revoked'.split())
    assert not any(e[k] for k in 'first secondary unknown new_steps slot buffer active extra_threads'.split())
    assert e['fd']==-1 and e['step']==e['native_rows']==total and count==d.cfg['repetitions']
    assert d.cfg['hold']==.5 and np.allclose(np.degrees(d.cfg['goal']),[120,120]) and np.allclose(np.degrees(d.cfg['home']),[5,10])
    assert d.get('identifier_off')==read(FROZEN/'runs/B03/identifier_off.json')
    seen=d.get('continuity')
    assert all(v['identity']==seen[0]['identity'] and v['model']==351 and v['step']==S+20*v['k'] for v in seen)
    flags=d.get('physics');core=d.get('core');proof=d.get('physical_proof')
    assert n==core['calls']==core['native']==core['predictions'] and not core['fallback']
    assert not proof['limit_violations'] and proof['verified_native_torque']==20*n
    for k in ('rom_violation_steps','shank_bed_contact_steps','missing_interface_load_observation_count'):
        assert not any(flags[k].values())
    ticks=np.empty(total+1);ticks[0]=0;ticks[1:]=DT
    np.cumsum(ticks,out=ticks)
    caps=[];stamp=-1
    for sensor in d.lists('sensor_samples',verify=True):
        assert sensor['sample_time_s']==ticks[len(caps)*20] and sensor['source_capture_ns']>stamp
        stamp=sensor['source_capture_ns'];caps.append(stamp)
    assert len(caps)==P+n+1
    active={0:(0,10,0,None)}
    for v in d.plans:
        k,idx,src=map(int,part(v,'k idx source'))
        assert idx not in active and (src==k if v.get('static_bottom') else src<k)
        active[idx]=(k,k+int(v.get('duration') or 10),src,v['digest'])
    entries=d.get('bottom')
    assert all(v['jet']==v['prior_jet'] and not np.any(v['jet'][1:]) for v in entries)
    tasks=[q['token'] for q in read(d.raw/'worker.json') if not q['token'].get('prefix')]
    req=[v['request'] for v in tasks]+[v['idx'] for v in entries]
    assert sorted(req)==list(range(1,len(req)+1))
    retired=[v['idx'] for v in d.get('worker_events')['cancelled']]
    assert not set(retired).intersection(active)
    by_stamp={x:i-P for i,x in enumerate(caps)}
    for v in tasks:
        i=by_stamp[v['capture']]
        assert v['source']==ticks[S+20*i] and v['fork']>S+20*i and d.done[v['rep']-1]['start']<=i<d.done[v['rep']-1]['k']
    expected=np.empty((n,3),dtype=int)
    seam=set();first={};move={};flat={}
    for j,((a,h,t,b),r) in enumerate(zip(d.parts,d.done),1):
        s=d.anchors_for(j);m=s['M']['k']
        assert a==s['A']['k']<m<b==s['T']['k'] and r['final']==(j==count)
        assert r['commit']['accepted'] and r['projection']['ready'] and r['projection']['reference_ready']
        assert not r['commit']['truth_used_for_decision'] and r['commit']['actual_task_elapsed_s']<30
        assert r['commit']['scientific_validity_age_s']==0 and sum(o['credited_s'] for o in d.get('phase_%02d'%j)['dwell'])>=.5-1e-12
        c=b if r['final'] else r['next_k']
        if j<count:
            assert b<r['B']<=b+10 and c-r['B']==d.cfg['extra_ticks'] and c==d.parts[j][0]
            seam.update(range(b,d.anchors_for(j+1)['M']['k']+1))
        expected[a:c,0]=j;expected[a:c,1]=np.arange(c-a);expected[a:c,2]=3*(j-1)
        expected[h:c,2]+=1;expected[t:c,2]+=1
        first[a]=j;move[m]=j
        for i in range(d.done[j-2]['k'] if j>1 else a,m):flat[i]=j
    receipts=d.lists('command_receipts',verify=True)
    hsh=hashlib.sha256();last=-1;pos=0;ids=set();owner=-1;maxage=0
    def actual(start,x,clk,current):
        nonlocal last
        assert np.array_equal(x[:,0],ticks[start+1:start+1+len(x)])
        assert np.array_equal(x[:,1],np.arange(start,start+len(x))//20)
        assert np.isfinite(x).all() and np.all(x[:,2:7]>=0)
        hsh.update(x.tobytes())
        if not len(x):return
        assert np.all(np.diff(clk[:,1])>0) and np.all(clk[:,2]>=clk[:,1]) and clk[0,1]>last
        last=clk[-1,1]
        assert np.array_equal(np.repeat([r['command_torque_nm'] for r in current],20,axis=0),x[:,7:13])
        assert np.all([r.get('ack_ns',0) for r in current]<=clk[::20,1])
        for j,r in enumerate(current,start//20):
            assert r['receipt_index']==j and r['applied'] and r['native_steps']==20
            if j:assert r['parent']==j-1 and r['effect_step']==20*j==r['source_step']+20 and r['installed_ns']<=r['ack_ns']
    front=np.load(d.p/'front.npz')['data']
    actual(0,front,np.load(d.p/'front_time.npy'),[next(receipts) for i in range(P)])
    prev=next(receipts);q0={};lastz=front[-1]
    for j,block in enumerate(d.blocks):
        f=d.p/'segments'/block['file'];assert digest(f)==block['sha256']
        with f.open('rb') as fd:z=pickle.load(fd)
        size=len(z['frame']);x=z['x'][:,:37]
        assert pos==block['k']==z['k'] and j==block['ordinal'] and block['first']==pos*20 and len(x)==size*20==block['n']
        current=[prev]+[next(receipts) for _ in range(size)]
        actual(S+pos*20,x,z['time'],current[:-1])
        for l,v in enumerate(z['trace']):
            i=pos+l
            assert v['time_s']==v['source_s']==ticks[S+20*i] and v['capture']==caps[P+i]
            assert v['FAST_valid'] and v['Human20ms_valid'] and not v['evaluation_only_contact']
            assert np.array_equal(v['evaluation_only_human_state'],(x[l*20-1] if l else lastz)[25:29])
            if i==n:continue
            m,loc,ver=expected[i]
            ev=z['event'][l];s=current[l];r=current[l+1];g=z['guard'][l]
            assert (m,loc,ver)==part(ev,'rep local_k version'),(i,expected[i],part(ev,'rep local_k version'))
            assert ev['transition']==(i>=d.parts[m-1][-1]) and ev['k']==i and ev['parent']==P+i and ev['n']==S+i*20
            if i in seam:assert not ev.get('science_wait_start_ns')
            if i in first:assert z['clock'][l]['elapsed']==0.
            if i in flat:
                j0=flat[i];assert q0.setdefault(j0,s['q_ref_rad'])==s['q_ref_rad'],(i,j0)
            if i in move:assert q0[move[i]]!=s['q_ref_rad']
            assert s['end_physics_s']==r['start_physics_s']==ticks[S+(i+1)*20]
            assert r['source_sample_time_s']==v['time_s'] and r['source_capture_ns']==v['capture']
            assert g['written'] and g['predecessor']==P+i and np.array_equal(g['torque'],r['command_torque_nm'])
            assert r['supervisor_mode']=='TRACK' and r['model_version']==351 and r['validation_model_version']=='belief_351'
            assert owner<=ev['owner']==r['lease_id']
            owner=ev['owner'];ids.add(owner)
            left,right,src,sig=active[owner]
            if sig is None:active[owner]=(left,right,src,r['lease_sha'])
            else:assert r['lease_sha']==sig
            age=(i+1-src)*5;maxage=max(maxage,age)
            assert left<=i<right and 0<=age<100 and src==ev['source_plan']
            w=z['history_window'][l]
            assert w['end_s']==v['time_s'] and w['start_s']==ticks[(P+i-1)*20]
            assert w['contributions'][-1]['receipt_index']==P+i-1
            ref=np.concatenate([v[k] for k in ('reference_q_rad','reference_dq_rad_s','reference_ddq_rad_s2')])
            delta=abs(ref-(r['q_ref_rad']+r['dq_ref_rad_s']+r['stage1g_reference_acceleration_rad_s2']))
            assert not delta.any() or (i==left and delta.max()<=1e-10 and i not in first)
        pos+=size;prev=current[-1]
        if len(x):lastz=x[-1]
    assert pos==n and ids==set(active) and next(receipts,None) is None
    assert prev['receipt_index']==P+n and prev['native_steps']==0 and prev['cancelled_tail']==20 and prev['applied']
    for bl in d.catalog:
        if bl['key'] not in ('sensor_samples','command_receipts'):assert digest(d.runtime/bl['file'])==bl['sha256']
    report=dict(tag=d.tag,result='PASS',regression=reg,steps=total,physics37_sha256=hsh.hexdigest(),task=n,
          N=count,physical_s=total*DT,last_float_s=ticks[-1],cross_40_005=total>=160020,exact_binary64_steps=total,
          max_grid_difference_s=np.max(abs(ticks-np.arange(len(ticks))*DT)),requests=len(req),retired=retired,
          active_plans=len(ids),max_age_ms=maxage,closed=True,step_owners_torque_ACK=total,identity_snapshots=len(seen),
          receipt_count=len(caps),terminal_unused=P+n,fast_path=core,segments=len(d.blocks),runtime_chunks=len(d.catalog))
    write('checks/'+d.tag+'_continuity.json',report)
    print(d.tag,'PASS',total,hsh.hexdigest(),maxage,flush=True)
if __name__=='__main__':
    for name in sys.argv[1:]:verify(Data(name))
