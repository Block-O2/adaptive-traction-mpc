"""Independent full-rate diagnostic and hard-stop timing. All times are actual host ns differences."""
from evaluate import *
def ms(t,s):
    return (int(t)-int(s))/1e6 if t and s else None

def summarize(tag,group,field,x):
    v=np.array([row[field] for row in x if row.get(field)!=None])
    if not len(v):return []
    return [dict(tag=tag,group=group,field=field,n=len(v),mean=v.mean(),p50=np.percentile(v,50),p95=np.percentile(v,95),
               p99=np.percentile(v,99),p999=np.percentile(v,99.9),minimum=v.min(),maximum=v.max())]

def audit(tag):
    p=Path('runs')/tag
    get=lambda name:read(p/(name+'.json'))
    s=get('shutdown')
    front=get('front')
    events=rows(p/'front.csv')
    task=rows(p/'latency.csv') if (p/'latency.csv').exists() else []
    u=body(p)
    ref=body(Path('runs')/('B'+tag[-2:]))
    count=len(u)
    equality(u,ref[:count])
    assert s['step']==s['native_rows']==count and s['closed'] and s['lane_closed'] and s['reaped']
    assert s['executor_closed'] and not s['active'] and not s['new_steps'] and s['fd']==-1
    assert not s['unknown'] and not s['secondary'] and not s['buffer'] and s['persisted']
    if s['first']:
        assert count==s['first']['step']+s['first']['issued']
    else:
        assert count==len(ref) and s['status']=='COMPLETE'
    native=np.load(p/'front_time.npy')
    if (p/'native_clocks.npy').exists():native=np.vstack([native,np.load(p/'native_clocks.npy')])
    assert len(native)==count
    cycles=[]
    for kind,data in [('STARTUP',events),('TASK',task)]:
        prefix=kind=='STARTUP'
        for i,r in enumerate(data):
            # The terminal prefix row is the TASK entry sample, not a
            # separate control candidate. Count its execution under k=0.
            if prefix and int(r['s'])==S and not r.get('error') and not r.get('ready_ns'):continue
            if not prefix and not r.get('rep') and not r.get('fault'):continue
            global_i=i if prefix else i+2048
            step=global_i*20
            ideal=r['deadline' if prefix else 'deadline_ns']
            start=r['start' if prefix else 'begin_ns']
            stop=r.get('end' if prefix else 'frame_end_ns')
            ready=r.get('ready_ns' if prefix else 'candidate_ns')
            last=r.get('available_ns')
            cpu=ms(r.get('cpu_end'),r['cpu']) if prefix else (int(r['cpu_until_frame_end'])/1e6 if r.get('cpu_until_frame_end') else None)
            cpu_to_ready=ms(r.get('ready_cpu' if prefix else 'candidate_cpu'),r['cpu' if prefix else 'thread_start'])
            effect=native[step+20,1] if step+20<count else None
            diff=ms(last,ideal)
            shift=int(r['availability_step'])-(step+20) if r.get('availability_step') else None
            if shift is not None:
                assert diff is not None and shift>=0 and (shift>0)==(diff>0)
            cycles.append(dict(tag=tag,i=global_i,step=step,k=None if prefix else i,
                   group=kind if prefix else ('transition' if r['transition']=='True' else 'R'+r['rep']),
                   phase=r['stage' if prefix else 'phase'],wall_ms=ms(stop,start),thread_cpu_ms=cpu,
                   ready_wall_ms=ms(ready,start),ready_cpu_ms=cpu_to_ready,dispatch_ms=ms(r.get('dispatch_ns'),start),
                   feedback_ms=None if prefix else ms(r.get('d5_ns'),r.get('d5_cpu_start') and r['health_ns']),
                   source_first_step_ms=ms(effect,r.get('source_ns')),offer_minus_D_ms=ms(r.get('offered_ns'),ideal),
                   ack_minus_D_ms=ms(r.get('ack_ns'),ideal),V_minus_D_ms=diff,
                   native_grid_offset=shift,miss=None if shift is None else int(shift!=0),fault=r.get('error' if prefix else 'fault',''),
                   review_late=int(bool(r.get('review_ns')) and int(r['review_ns'])>int(r['release_ns'])),
                   release_lag_ms=ms(start,r['nominal' if prefix else 'release_ns'])))
    jobs=[]
    for f,pre in [('prefix_jobs.csv',True),('plans.csv',False)]:
        if not (p/f).exists():continue
        for x in rows(p/f):
            jobs.append(dict(tag=tag,group='STARTUP' if pre else 'rest' if x['kind']=='rest' else 'MPC',
                step=int(x['source_step']) if pre else S+int(x['source'])*20,phase=x['stage' if pre else 'phase'],
                request=x['idx'],worker_ms=ms(x['we'],x['ws']),
                ready_ms=ms(x['decoded'],x['capture']) if pre else float(x['ready_ms']),
                solve_ms=None if pre else float(x['solve_ms']),proof_ms=None if pre else float(x['proof_ms']),
                wait_after_fork_ms=None if pre else ms(x['static'],task[int(x['k'])]['release_ns'])))
    denied=s['first']
    failed=next((row for row in cycles if row['fault']),None)
    sampled=[v for v in cycles if v['miss'] is not None]
    misses=[v for v in sampled if v['miss']]
    result=dict(tag=tag,scientific_prefix_exact=True,count=count,duration_s=count*NATIVE,
                complete=not denied,strict=tag.startswith('enforce'),first_refusal=denied and denied['message'],
                refusal_step=denied and denied['step'],first_diagnostic_or_refusal=failed and failed['fault'],
                first_alert_i=failed and failed['i'],first_alert_phase=failed and failed['phase'],
                samples_with_V=len(sampled),unavailable=len(cycles)-len(sampled),misses=len(misses),
                worst_native_grid_offset=max((v['native_grid_offset'] for v in sampled),default=None),
                startup_misses=sum(v['group']=='STARTUP' for v in misses),review_late=sum(v['review_late'] for v in cycles),
                near_handoff_misses=sum(2354<=v['k']<=2434 for v in misses if v['k'] is not None),
                worst_V_minus_D_ms=max((v['V_minus_D_ms'] for v in sampled),default=None),
                peak_release_lag_ms=max(v['release_lag_ms'] for v in cycles),
                end_owner=s['last_physical'],end_owner_steps=s['last_receipt_steps'],closed=s['closed'],
                extra_steps=s['new_steps'],sha=sha(u))
    if result['strict'] and not denied:assert not misses and not result['unavailable'] and not result['review_late']
    print(result)
    stats=[]
    for group,sel in [('ALL',cycles),('TASK',[z for z in cycles if z['k'] is not None]),
                      ('T_pm200',[z for z in cycles if z['k'] is not None and 2354<=z['k']<=2434])]+[
                           (g,[z for z in cycles if z['group']==g]) for g in ['STARTUP','R1','transition','R2']]:
        for key in 'wall_ms thread_cpu_ms ready_wall_ms ready_cpu_ms dispatch_ms feedback_ms source_first_step_ms offer_minus_D_ms ack_minus_D_ms V_minus_D_ms release_lag_ms'.split():
            stats+=summarize(tag,group,key,sel)
    for g in ('STARTUP','MPC','rest'):
        for key in ('worker_ms','ready_ms','solve_ms','proof_ms','wait_after_fork_ms'):
            stats+=summarize(tag,'plan_'+g,key,[z for z in jobs if z['group']==g])
    save(tag+'_ticks',cycles)
    return result,stats,jobs,[z for z in cycles if z['fault'] or z['miss'] or z['review_late'] or
                             z['k'] in (2393,2394,2395,2396,2397,2398,2407,2408,2409)]

if __name__=='__main__':
    results=[];stats=[];jobs=[];exception=[]
    for tag in sys.argv[1:] or ['diagnostic02','enforce02','diagnostic03','enforce03']:
        r,s,j,o=audit(tag)
        results.append(r);stats+=s;jobs+=j;exception+=o
    for key,values in [('timing',results),('timing_stats',stats),('timing_events',exception),('planning_time',jobs)]:
        save(key,values)
