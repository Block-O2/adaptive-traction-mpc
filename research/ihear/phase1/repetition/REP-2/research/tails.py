"""Attribute science-mode long tails with measured timestamps, without inferring unrecorded causes."""
from records import *
def analyze(tag):
    d=Data(tag)
    w={v['token']['request']:v for v in read(d.raw/'worker.json') if not v['token'].get('prefix')}
    sol={v['request_id']:v['solve_ms'] for v in read(d.raw/'planning.json')}
    times=[];per=[];pc=[]
    for row in d.blocks:
        with open(d.p/'segments'/row['file'],'rb') as f:items=pickle.load(f)
        for evt in items['event']:
            if not evt.get('candidate_ns'):continue
            k=evt['k'];begin=evt['begin_ns'];stop=evt['candidate_ns']
            overlapping=any(v['start']<stop and v['end']>begin for v in d.blocks)
            already_writing=any(v['start']<=begin<v['end'] for v in d.blocks)
            wait=(evt.get('science_wait_end_ns',0)-evt.get('science_wait_start_ns',0))/1e6
            assert wait>=0
            owner=evt['owner'];wk=w.get(owner)
            duration=(stop-begin)/1e6
            times.append(dict(k=k,physical_step=evt['n'],rep=evt['rep'],phase=evt['phase'],local_k=evt['local_k'],
                     transition=evt['transition'],owner=owner,wall_ms=duration,wait_ms=wait,
                     thread_cpu_ms=(evt['candidate_cpu']-evt['thread_start'])/1e6,concurrent_block=overlapping,
                     worker_solve_ms=sol.get(owner),worker_full_ms=(wk['finish'][0]-wk['start'][0])/1e6 if wk else None,
                     worker_cpu_ms=(wk['finish'][1]-wk['start'][1])/1e6 if wk else None,
                     writing_at_begin=already_writing,reviewed=bool(evt.get('review_ns'))))
    assert len(times)==d.parts[-1][-1]
    save(tag+'_control_above5ms',[v for v in times if v['wall_ms']>5])
    for j in range(1,31):
        seq=[v for v in times if v['rep']==j and not v['transition']]
        bad=max(seq,key=lambda v:v['wall_ms'])
        worker=[v for v in w.values() if v['token']['rep']==j]
        per.append(dict(rep=j,k=bad['k'],phase=bad['phase'],max_ms=bad['wall_ms'],at_peak_wait_ms=bad['wait_ms'],
                 at_peak_CPU_ms=bad['thread_cpu_ms'],at_peak_concurrent_block=bad['concurrent_block'],
                 max_worker_ms=max((v['finish'][0]-v['start'][0])/1e6 for v in worker),
                 worker_requests=len(worker),mpc_solves=sum(v['token']['request'] in sol for v in worker),
                 max_solve_ms=max(sol[v['token']['request']] for v in worker if v['token']['request'] in sol),
                 above5=sum(v['wall_ms']>5 for v in seq)))
    save(tag+'_tails',per)
    for key,pred in [('all',lambda v:True),('motion',lambda v:not v['transition']),('bridges',lambda v:v['transition']),
            ('start_bridge_to_M',lambda v: v['transition'] or (v['rep']>1 and v['local_k']<=d.anchors_for(v['rep'])['M']['k']-d.parts[v['rep']-1][0])),
            ('overlap_writer',lambda v:v['concurrent_block']),('other',lambda v:not v['concurrent_block']),
            ('writing_at_begin',lambda v:v['writing_at_begin']),('idle_at_begin',lambda v:not v['writing_at_begin'])]:
        seq=[v for v in times if pred(v)]
        v=np.array([x['wall_ms'] for x in seq])
        pc.append(dict(group=key,count=len(seq),median_ms=np.median(v),p99_ms=np.percentile(v,99),peak_ms=v.max(),
             cpu_p99_ms=np.percentile([x['thread_cpu_ms'] for x in seq],99),
             wait_total_ms=sum(x['wait_ms'] for x in seq),over5=int(sum(v>5)),over50=int(sum(v>50))))
    save(tag+'_wall_groups',pc)
    rows0=[x for x in rows('tables/'+tag+'_timing.csv') if x['part'].startswith('R')]
    trends=[]
    for key in 'control_ms_p50 control_ms_p99 control_ms_p100 info_ms_p50 cpu_ms_p50 mpc_ms_p50 mpc_ms_p99 mpc_ms_p100 main_peak_MiB child_peak_MiB rotation_us_p100'.split():
        y=np.array([float(v[key]) for v in rows0])
        trends.append(dict(metric=key,first5=y[:5].mean(),last5=y[-5:].mean(),descriptive_slope_per_round=np.polyfit(range(len(y)),y,1)[0],max=y.max()))
    save(tag+'_trends',trends)
    # Static event predicate on recorded samples. No simulation or clock editing.
    for v in rows('tables/'+tag+'_clock.csv'):
        assert float(v['previous_credit_s'])+1e-12 <.5 <=float(v['credited_s'])+1e-12
        assert v['all_valid']=='True'
if __name__=='__main__':analyze(sys.argv[1] if len(sys.argv)>1 else 'R30')
