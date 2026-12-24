"""Fixed physical windows include a plateau if the motion has already finished."""
from common3 import *
import pandas as pd
def tab(name):return pd.read_csv('tables/'+name+'.csv')
def audit():
    cases=read('checks/sessions.json')
    tested={v['tag']:v['repetitions'] for v in cases if v['verified']}
    df=tab('phases');rep=tab('repetitions');cost=tab('costs');trans=tab('transitions')
    assert len(rep)==sum(tested.values())==len(df)//4
    assert len(trans)==len(rep)-len(tested)
    assert (df.complete & (df.age_ms<100)).all()
    assert rep.complete.all() and trans.complete.all()
    faults='guard_violations prewrite_rejects rom_steps contact_steps load_violations missing_measurement invalid_commands protection_interventions command_age_faults authority_faults fallback'.split()
    q=tab('main');ph=tab('paired')
    assert set(q.tag)==set(tested)
    paired=ph[ph.rep==3].set_index(['tag','phase'])
    periods=sorted({round(float(q[q.tag=='D0']['T'].iloc[0]),3),6.,round(q['T'].max(),3)})
    values=[];panels=[];schedule=[];grants=[]
    for tag,N in tested.items():
        sim=Data(tag)
        actual={int(x['idx']):x for x in sim.plans}
        for item in read(sim.raw/'planning.json'):
            opt=item.get('rep3',{})
            if not opt.get('chosen'):continue
            request=item['request_id']
            gate=actual[request]
            assert gate['digest']==item['choice']['digest']==item['digest']
            assert item['choice']['status']=='passed' and gate['phase']=='OUTBOUND'
            assert int(gate['k'])==sim.parts[opt['rep']-1][0]+opt['k']
            grants.append(dict(tag=tag,rep=opt['rep'],request=request,applied_at=gate['k'],
                  **project(item['choice'],'kind status J u0 u1 t0 t1 digest')))
        z,y,c=source(sim,3)
        r=rep[rep.tag==tag]
        cc=cost[cost.tag==tag].set_index('part')
        a=paired.loc[(tag,'OUT')]
        s=dict(tag=tag)
        for p in ['OUT','HOLD','RET','ALL']:
            stats=paired.loc[(tag,p)]
            for field in ['T','JF','JM','Favg','Fmax','Mavg','Mmax','tracking','jRMS','dJF','dJM','dT_ms']:
                s[p+'_'+field]=stats[field]
        totals=cc.loc['session']
        for k in ('duration_s','JF_Ns','JM_Nms'):
            assert abs(totals[k]-cc.drop('session')[k].sum())<1e-7
            s['session_'+k]=totals[k]
            s['transitions_'+k]=cc.loc[[v for v in cc.index if v.startswith('T')],k].sum()
        panels.append(s)
        for T in periods:
            end=round(T/DT)
            assert end<len(z)
            x=z[:end+1]
            state=['OUT','HOLD','RET'][np.searchsorted(c[1:]*20,end,side='right')]
            w=wr_metrics(x[:,31:37],T)
            k=end//20
            e=np.degrees(x[:-1:20,25:27]-y[:k,:2])
            values.append(dict(tag=tag,rep=3,stage_at_end=state,out_complete=bool(end>=20*c[1]),
                hold_s=min(max(0.,T-c[1]*.005),(c[2]-c[1])*.005),out_T=c[1]*.005,
                hip_end_deg=np.degrees(x[-1,25]),knee_end_deg=np.degrees(x[-1,26]),**w,
                jRMS=m.rms(np.degrees(np.diff(x[:,29:31],axis=0)))/DT,tracking=m.rms(norm(e))))
        for j in range(1,N+1):
            row=df[(df.rep==j)&(df.tag==tag)]
            d=row.set_index('phase')
            for key in ['T','JF','JM']:
                assert abs(d.loc['ALL',key]-d.loc[['OUT','HOLD','RET'],key].sum())<1e-7
            schedule.append(dict(tag=tag,rep=j,hold_ms=round(1000*d.loc['HOLD','T']),
                 prior_gap_ms=round((sim.parts[j-1][0]-sim.parts[j-2][3])*5) if j>1 else 0))
    for x in values:
        b=next(y for y in values if y['tag']=='D0' and y['T']==x['T'])
        for k in ('JF','JM','Favg','Fmax','Mavg','Mmax','jRMS','tracking'):
            x['d'+k]=x[k]-b[k];x['pct_'+k]=100*(x[k]/b[k]-1)
    save('duration',values);save('overview',panels);save('clocks',schedule);save('grants',grants)
    plans=tab('interface');attempts=tab('attempts')
    assert (plans.selected==plans.activated).all()
    assert len(grants)==plans.activated.sum()
    groups=[]
    for tag,N in tested.items():
        events=attempts[(attempts.tag==tag)&(attempts.rep==3)&(attempts.state!='off')]
        timings=tab(tag+'_timing')
        timing=timings[timings.rep==3].iloc[0]
        valid=read('checks/'+tag+'_continuity.json')
        cap=read('checks/'+tag+'_resources.json')
        assert valid['closed'] and valid['step_owners_torque_ACK']==valid['steps']
        out=dict(tag=tag,N=N,steps=valid['steps'],age_max=valid['max_age_ms'],plans=valid['active_plans'],
                 attempts=len(events),rejected=(events.state=='rejected').sum(),
                 offered=(events.state=='passed').sum(),applied=events.chosen.sum(),
                 extra_p95=events.extra_ms.quantile(.95) if len(events) else 0.,
                 disk_mb=cap['disk_bytes']/1e6,peak_MiB=cap['peak_rss_kib']/1024,
                 **{k:timing[k] for k in ('frame_ms_p95','control_ms_p95','cpu_ms_p95','mpc_ms_p95')})
        groups.append(out)
    save('host',groups)
    v=tab('host')
    summary=dict(total_runs=len(cases),verified=len(tested),failed=[v['tag'] for v in cases if not v['verified']],
        physical_steps=v.steps.sum(),cycles=len(rep),transitions=len(trans),
        N=tested,age_max_ms=v.age_max.max(),clock_groups=sorted(set(rep.hold_s.round(3))),
        min_mobile_mm=df.gap_mobile.min(),min_gap_mm=df.gap_min.min(),max_use=df.torque_use.max(),
        task_calls=rep.calls.sum(),task_native=rep.native.sum(),task_guard_writes=rep.guard_writes.sum(),
        zero_counts={k:rep[k].sum() for k in faults},transitions_ms={k:sorted(set(trans[k])) for k in ['T_to_A_ms','A_to_M_ms','T_to_M_ms']},
        transition_fallbacks=trans.fallback.sum(),transition_tasks=trans.cpp.sum(),peak_memory_MiB=v.peak_MiB.max(),
        source_gap=plans.source_err.max(),armed_reps=len(plans),attempts=(attempts.state!='off').sum(),
        rejected=(attempts.state=='rejected').sum(),chosen=plans.selected.sum(),activated=plans.activated.sum())
    print(summary)
    write('checks/overall.json',summary)
if __name__=='__main__':audit()
