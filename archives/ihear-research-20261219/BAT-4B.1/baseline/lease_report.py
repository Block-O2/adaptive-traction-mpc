"""Independent timing/lineage reconstruction for the released m=20 path.
Original origin, review source, first activation, individual command and end
are different clocks. No wall clock time in the scientific control law.
"""
from host_exact import *
from collections import Counter

def audit(t):
    p=source_for(t);f=get(p,'front');N=f['n'];E=f['epoch']
    c=read(p,'latency');a=read(p,'plans')
    b=get(p,'receipts');worker=get(p,'worker_events')
    assert f['m']==20 and len(b)==len(c) and len(b)==get(p,'D_RESULT')['ticks']+1
    timed=f['mode']!='science'
    assert f['task'] and b[0]['effect_step']==N and b[0]['native_steps']==20
    killed={z['idx'] for z in worker['cancelled']}
    fork={int(z['idx']):z for z in a}
    assert killed.isdisjoint(fork)
    active={int(z['k']):int(z['idx']) for z in a}
    origin={int(z['origin']):z['origin_digest'] for z in a if z['kind']=='new'}
    assert len(fork)==len(active)==len(a)
    assert all(int(r['source'])<=int(r['k']) for r in a)
    key=0;first=0;stop=10;opened=[];rows=[]
    for k,(e,r) in enumerate(zip(c,b[1:])):
        v=lambda item:int(e[item])
        if k in active:
            assert k==stop and active[k]>key
            key=active[k];first=k;stop=k+int(fork[key].get('duration') or 10)
        n=N+20*k;eff=n+20
        assert key==r['lease_id']==v('owner') and v('k')==k and first<=k<stop and 1<=stop-first<=10
        assert v('n')==r['source_step']==n and v('effect')==r['effect_step']==eff
        assert r['parent']==b[k]['receipt_index']==v('parent') and r['receipt_index']==r['parent']+1
        assert r['task_phase']==e['phase'] and r['lease_sha']==r['stage1g_reference_schedule_digest']
        if key:
            plan=fork[key]
            assert plan['kind']==e['kind'] and v('origin')==int(plan['origin'])
            assert r['lease_sha']==plan['digest'] and v('source_plan')==int(plan['source'])
            # Selected suffixes retain the original trajectory digest despite
            # the new SHA of the sliced executable schedule.
            if plan['kind']=='inc':assert origin[v('origin')]==plan['origin_digest']
            assert int(plan['capture'])==int(c[v('source_plan')]['source_ns'])
            assert int(plan['static'])<=v('planned_ns')
        else:assert v('origin')==v('source_plan')==0 and e['kind']=='rest'
        src=v('source_plan');old=v('origin')
        assert 0<=old<=src<=first<=k and 0<k+1-src<20
        actual=r['native_steps'];assert actual==(20 if k<len(c)-2 else 0)
        assert eff+actual<=N+(stop+1)*20 and eff>=N+(first+1)*20
        if actual==0:assert r['cancelled_tail']==20
        phase=fork[key]['phase'] if key else 'OUTBOUND'
        if phase!=e['phase']:
            assert (phase,e['phase']) in (('OUTBOUND','HOLD'),('HOLD','RETURN'))
            assert np.all(np.asarray(r['dq_ref_rad_s'])==0) and np.all(np.asarray(r['stage1g_reference_acceleration_rad_s2'])==0)
            if rows and rows[-1]['owner']==key and rows[-1]['overlap']:assert b[k]['q_ref_rad']==r['q_ref_rad']
        source_ns=int(c[src]['source_ns']);orig_ns=int(c[old]['source_ns'])
        assert 0<source_ns<=v('source_ns')<=v('available_ns')<=v('installed_ns')<=v('ack_ns')
        d=dict(tag=t,k=k,owner=key,kind=e['kind'],phase=e['phase'],overlap=phase!=e['phase'],owner_phase=phase,
           lease_enter=first,lease_end=stop,source=src,origin=old,first=k==first,tau_id=r['receipt_index'],begin=eff,end=eff+actual,
           native=actual,origin_ms=(k+1-old)*5,fresh_ms=(k+1-src)*5,executed_end_ms=(k+1-src)*5+actual*.25,
           feedback_ms=(eff-n)*.25,issued_age_ms=(v('available_ns')-source_ns)/M,
           installed_age_ms=(v('installed_ns')-source_ns)/M,origin_host_ms=(v('installed_ns')-orig_ns)/M,
           real_tau_ms=(v('installed_ns')-v('source_ns'))/M,static_to_install_ms=(v('installed_ns')-int(fork[key]['static']))/M if key else None,
           effective_grid_age_ms=(E+H0*eff-source_ns)/M if timed else None,tagged_late=(v('available_ns')>E+H0*eff) if timed else None)
        rows.append(d)
        if k==first:opened.append(d)
    table(t+'_command_leases',rows)
    assert len(opened)==len(a)+1
    stats=[]
    for label,x in [('commands',rows),('forks',opened),('new',[r for r in opened if r['kind']=='new']),
                   ('suffix',[r for r in opened if r['kind']=='inc']),('rest',[r for r in opened if r['kind']=='rest'])]:
        for item in ('origin_ms','fresh_ms','executed_end_ms','feedback_ms','issued_age_ms','installed_age_ms','origin_host_ms',
                     'real_tau_ms','effective_grid_age_ms','static_to_install_ms'):
            z=[r[item] for r in x if r[item]!=None]
            if not z:continue
            y=np.asarray(z)
            stats.append(dict(tag=t,mode=f['mode'],group=label,item=item,n=len(z),p50=np.median(y),p95=np.percentile(y,95),
                p99=np.percentile(y,99),max=y.max(),ge55=int(sum(y>=55)),ge100=int(sum(y>=100)),gt100=int(sum(y>100))))
    summary=dict(tag=t,mode=f['mode'],k=len(rows),workers=len(set(v['worker'] for v in a)),
          requests=len(a)+len(killed),rejected=len(killed),selected=len(a),entrystatic=1,
          **Counter(x['kind'] for x in a),overlap=sum(x['overlap'] for x in rows),owner_largest=max(x['owner'] for x in rows),
          oldest_effect_ms=max(x['origin_ms'] for x in rows),max_review_ms=max(x['fresh_ms'] for x in rows),
          activation_at_least_100=sum(x['installed_age_ms']>=100 for x in opened),
          individual_at_least_100=sum(x['installed_age_ms']>=100 for x in rows),
          maximum_lease_ticks=max(x['lease_end']-x['lease_enter'] for x in rows),cancelled_tail=int(b[-1]['cancelled_tail']))
    print(summary)
    return stats,summary
H0=250000
if __name__=='__main__':
    data=[];all_stats=[]
    for tag in sys.argv[1:]:
        q,v=audit(tag);data.append(v);all_stats+=q
        table('lease_summary',data);table('distributions',all_stats)
