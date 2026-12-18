"""Separate mode-specific C1b records from the unchanged physical and decision fields."""
from metrics import *
def check_full(p,reference,current):
    E,c,ev=reconstruct(p)
    assert len(ev)==4442 and len(c)==88840 and all(r['available'] and not r['late'] for r in ev)
    with gzip.open(p/'native/runtime_artifacts.json.gz','rt') as h:
        entries=[r for r in json.load(h)['wall_physics']['command_receipts'] if r.get('applied')]
    orig=json.loads(reference);rows=json.loads(current)
    assert len(entries)==4443 and len(rows)==len(orig)==2395
    keys=set('actual_command_available_ns availability_target_step clock_version quantization_delay_ns host_write_minus_effective_grid_ns write_path prepared_at_ns'.split())
    changed=Counter()
    for i,(v,e) in enumerate(zip(entries[1:],ev),1):
        assert i==v['command_id'] and v['write_path']=='C1b'
        assert v['clock_version']=='C1b_CAUSAL_CEIL_GRID_WRITE_ONCE'+('_WITH_FINAL_INTERLOCK' if i>2048 else '')
        a=v['actual_command_available_ns'];due=E+i*P
        assert a==v['staged_at_ns']==e['available']
        assert 0<=due-a<H and v['quantization_delay_ns']==due-a==-v['host_write_minus_effective_grid_ns']
        assert v['availability_target_step']==(a-E+H-1)//H==20*i
        assert v['effective_activation_ns']==v['conservative_activation_ns']==due
        assert v['installed_ns']==e['install'] and v['ack_ns']==e['ack']
        if i<=2048:assert due<=v['prepared_at_ns']<=v['installed_ns']
        else:assert 'prepared_at_ns' not in v
        if i>=2048:
            old,new=orig[i-2048],rows[i-2048]
            keys2={k for k in old.keys()|new.keys() if k not in old or k not in new or old[k]!=new[k]}
            assert keys2<=keys and old['write_path']=='measured_scientific'
            for k in keys:assert new.get(k)==v.get(k)
            changed.update(keys2)
    assert set(changed)==keys
    plans,_=planner(p,E,ev)
    task=[x for x in plans if x['section']=='task']
    assert not any(x['late'] for x in task)
    summary=dict(tag=p.name,n=len(ev),first_actions=len(ev)-1,keys=dict(changed),original_epoch=E,
       min_margin_ns=min(x['D']-x['available'] for x in ev),max_margin_ns=max(x['D']-x['available'] for x in ev),
       max_ack_lag_ms=max(x['ack_lag'] for x in ev),first_over_1ms=sum(x['first']>x['D']+M for x in ev),
       min_slack_review_ms=-max(x['review_lag'] for x in task),reviews=len(task),final_steps=entries[-1]['native_steps'])
    (B/'results'/(p.name+'_strict.json')).write_text(json.dumps(summary,indent=2))
    print('verified strict ledger',summary)
    return True
