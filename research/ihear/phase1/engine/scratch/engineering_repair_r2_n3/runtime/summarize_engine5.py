"""Real host scores, attributed native steps, thread-clock sections, original FAST."""
from collections import Counter
from pathlib import Path
import gzip,json,os,sys
import numpy as np
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root.parent))
sys.path.insert(0,str(root.parent/'S'))
from report_outcomes44 import assess
from physical5 import metrics,ni
data=Path(os.environ['P43_DATA']); hist=data.parent.parent/'single_layer_force_mpc_v01_pilot4_4'
def read(p):return json.loads(p.read_text())
def fast(x):
    v=x['fast'];p=v['p'];q=x['quant']
    return bool(p and p[0]<=5.5 and p[1]<=7.5 and p[2]<=10 and v['over10']<=.05 and x['missed']<=.15 and v['roll'] is not None and v['roll']<=6 and x['backlog']<=100 and q and q[-1]<=.25001 and x['expired_at_install']==0)
def costs(m):
    if not len(m):return []
    return np.percentile(m,[50,95,99,100]).tolist()
out={};profiles={}
for p in sorted((data/'measurements').glob('host_*')):
    tag=p.name;path=data/'B'/tag;audit=p/'audit43.json'
    if not audit.exists():
        log=data/(tag+'.log')
        if log.exists():out[tag]=dict(status='NO_TASK_AUDIT',tail=log.read_text(errors='replace').splitlines()[-3:])
        continue
    a=read(audit);f=a['fast'];task=a['phase']=='TASK'
    d=dict(status=a['status'],phase=a['phase'],duration=a['dur'],reason=a.get('last_attempt_error') or a.get('exception') or a.get('failure_reason') or a.get('reason'),fast=fast(a),qualified=assess(a,fast) if 'registration_age' in a and 'host_B_' not in tag else False,scorer=a['scorer'],timing=f,missed=a['missed'],backlog=a['backlog'],quant=a['quant'],expired=a['expired_at_install'],
        install=a['cost'].get('install_lag'),current=a['cost'].get('current'),protection=[a[x] for x in ['unowned','actual_torque_mismatch','native_excess','positive_count_mismatch','unguarded_prefix_crossings']],reg_age=a.get('registration_age'),first_age=a.get('suffix_age'),later_age=a.get('follow_reference_age_ms'),over100=a.get('reference_over100_follow'),feedback_age=a.get('feedback_age'),plan_age=a.get('age'),stop=a['loaded_stops'],leases=a.get('lease_overrun_ms'),ordinary=a.get('ordinary'),steps=a['steps'],gaps=a.get('campaign'),phase_transitions=a.get('phase_transitions'))
    events=read(p/'provider.json') if (p/'provider.json').exists() else []
    d['planning_cost']={k:a['cost'].get(k) for k in ('dispatch','worker','return_ipc','poll','collect','current')}
    d['first_host_age']=a.get('host_suffix_age')
    d['strict55']=[a.get('strict55_activation_exceed',0),a.get('strict55_first_exceed',0)]
    d['last_events']=[v for v in events if v['event'] in ('lease_failure','native_offset_reject','rejection','brake_latch','loaded_stop','commit_expiry','first_age_reject')][-6:]
    if not d['reason'] and d['status']!='COMPLETE':
        d['reason']=next((str(v.get('reason') or v['event']) for v in reversed(d['last_events']) if v['event']!='brake_latch'),None)
    # The scientific timing mode and nominal template never stand in for host command qualification.
    if (path/'scoring/score.json').exists() and (path/'dense.npy').exists() and task:
        try:d['physical']=metrics(path,True)
        except (ValueError,IndexError) as err:d['metric_exception']=str(err)
    traces=read(p/'service5.json') if (p/'service5.json').exists() else []
    if traces:
        ep=read(p/'execution.json')['epoch_ns']
        with gzip.open(p/'wall.json.gz','rt') as g:w=json.load(g)
        origin=w['origin_physics_s'];start=ep+round((a['start']-origin)*1e9);end=traces[-1][1]
        rows=[x for x in traces if x[0]>=start]
        def tab(rows):
            elapsed=[(x[1]-x[0])/1e6 for x in rows];cpu=[x[2]/1e6 for x in rows]
            return dict(n=len(rows),wall_ms=costs(elapsed),cpu_ms=costs(cpu),gap_ms=costs(np.subtract(elapsed,cpu)),steps=costs([x[4]-x[3] for x in rows]),worst=sorted(rows,key=lambda x:x[1]-x[0],reverse=True)[:3])
        d['service']=tab(rows);d['tail_service']=tab([x for x in rows if x[1]>=end-100_000_000])
        del w
    out[tag]=d
for name,d in out.items():
    if not d.get('status')=='COMPLETE' or name.startswith('host_B') or 'physical' not in d:continue
    case=int(name.split('_')[2]);ref=data/'B'/f'host_B_{case}_1'
    historical=False
    if not (ref/'scoring/score.json').exists():
        historical=True;ref=hist/'B'/f'B_case{case:02d}'
    if not (ref/'scoring/score.json').exists():continue
    if read(ref/'scoring/score.json')['status']!='COMPLETE':continue
    assert read(ref/'scoring/score.json')['registered_case_sha256']==d['physical']['case_hash']
    layer=data/'B'/name
    base=ni.profile(ref,True);cand=ni.profile(layer,True)
    ca=read((hist if historical else data)/'measurements'/ref.name/'audit43.json')
    keys=('unowned','actual_torque_mismatch','native_excess','expired_at_install','positive_count_mismatch','unguarded_prefix_crossings')
    base['axes']['HOST_EXECUTION_CAUSAL_VALID']='PASS' if all(ca[k]==0 for k in keys) else 'FAIL'
    cand['axes']['HOST_EXECUTION_CAUSAL_VALID']='PASS' if not any(d['protection']) and d['expired']==0 else 'FAIL'
    d['B']=ref.name;d['B_historical']=historical;d['NI']=ni.ec.compare(cand,base)
(data/'engineering5.json').write_text(json.dumps(out,default=float))
for tag,d in out.items():print(tag,d['status'],d.get('fast'),d.get('qualified'),d.get('reason'),flush=True)

