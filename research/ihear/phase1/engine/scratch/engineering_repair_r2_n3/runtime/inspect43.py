import gzip,json,sys
from pathlib import Path
from collections import Counter
from analyze42 import stat,q
import math
import numpy as np

base=Path(__import__('os').environ['P43_DATA'])
def read(p):
    return json.load(gzip.open(p,'rt') if p.suffix=='.gz' else p.open())
def stats(tag):
    d=base/'measurements'/tag
    out=base/'B'/tag
    ev=read(d/'provider.json') if (d/'provider.json').exists() else []
    w=read(d/'wall.json.gz')
    ph=w['phase_boundaries'][-1]
    start=ph['start_physics_s']
    z=ph.get('end_physics_s') or w['origin_physics_s']+w['native_physics_steps']*.00025
    wr=[r for r in w['command_receipts'] if r.get('applied') and r.get('apply_ns') and start-1e-10<=r['start_physics_s']<z-1e-10]
    req=[e for e in ev if e['event']=='request']
    scored=out/'scoring/score.json'
    score=read(scored) if scored.exists() else {}
    src={e['id']:e for e in req}
    first={}
    for r in wr:
        if r.get('p43_mode') in ('D1','MPC','WAYPOINT_RECOVERY','TERMINAL_CAPTURE','TERMINAL') and r.get('native_steps',0)>0:
            first.setdefault(r['p43_segment'],r)
    arms=[e for e in ev if e['event']=='armed']
    ns=[r['apply_ns'] for r in wr]
    effects=[r['effective_activation_ns'] for r in first.values()]
    grids=max(1,math.ceil((z-w['origin_physics_s'])/.005-1e-7)-math.ceil((start-w['origin_physics_s'])/.005-1e-7))
    steps=Counter()
    for r in wr:
        steps[r.get('p43_mode','B')]+=r.get('native_steps',0)
    costs={}
    def add(k,v):costs[k]=q(v)
    for k,a,b in [('dispatch','worker_start','sent'),('worker','worker_end','worker_start'),('collect','collected','worker_end'),('return_ipc','ipc_ready','worker_end'),('poll','collected','ipc_ready')]:
        add(k,[(e[a]-e[b])/1e6 for e in req if a in e and b in e])
    add('serialization',[e['serialize_ns']/1e6 for e in req])
    add('current',[r['p43_check_ns']/1e6 for r in wr if 'p43_check_ns' in r])
    add('install_lag',[(r['owner_commit_host_ns']-r['effective_activation_ns'])/1e6 for r in wr if 'owner_commit_host_ns' in r])
    buckets=out/'exclusive.json'
    if not buckets.exists():
        buckets=d/'timings43.json'
    if buckets.exists():
        for k,v in read(buckets).items():
            if k.startswith('MainThread/'):costs[k.split('/')[1]]=v['p']
    normal_age=[(r['effective_activation_ns']-w['epoch_ns'])/1e6-(src[i]['source']-w['origin_physics_s'])*1000 for i,r in first.items()]
    leases=[round((r['start_physics_s']-w['origin_physics_s'])/.00025)+r['native_steps']-r['p43_end_step'] for r in wr if 'p43_end_step' in r]
    detail=dict(tag=tag,phase=ph['phase'],start=start,dur=z-start,status=score.get('status','EXCEPTION'),reason=score.get('abort_reason'),scorer=score.get('pass'),fast=stat(ns),missed=max(0,1-len({(t-w['epoch_ns'])//5_000_000 for t in ns})/grids),backlog=w['maximum_backlog_s']*1000,quant=q([(r['effective_activation_ns']-r['apply_ns'])/1e6 for r in wr]),expired=sum(r['effective_activation_ns']-r['source_capture_ns']>=100e6 for r in wr),age=score.get('maximum_plan_activation_age_ms'),suffix_age=q(normal_age),requests=len(req),armed=len(arms),normal=len(first),modes=dict(Counter(r['p43_mode'] for r in first.values())),moving=[len([r for r in first.values() if np.any(abs(np.array(src[r['p43_segment']]['origin'])[i:i+2])>1e-10)]) for i in (2,4)],window=(effects[-1]-effects[0])/1e9 if effects else 0,frequency=stat(effects),steps=steps,lease_excess=max([0]+leases),cost=costs,last_events=[(e['event'],e.get('reason',e.get('disposition',e.get('error')))) for e in ev[-4:]],last_receipts=[(r.get('exception'),r.get('cancelled_before_write_reason'),r.get('native_steps')) for r in w['command_receipts'][-4:]])
    if (d/'exception.json').exists():detail['exception']=read(d/'exception.json').splitlines()[-1]
    detail['gated_prefix_crossings']=sum(any(r['start_physics_s']<e['knot']-1e-9 and r['end_physics_s']>e['knot']+1e-9 and r['receipt_index']>=e['receipt'] for e in arms) for r in wr)
    detail['prefix_sample_after_knot']=sum(any(r.get('p43_sample',math.inf)<e['knot']-1e-9 and r['start_physics_s']>=e['knot']-1e-9 and r['receipt_index']>=e['receipt'] for e in arms) for r in wr)
    detail['unguarded_prefix_crossings']=sum(any(r['start_physics_s']<e['knot']-1e-9 and r['end_physics_s']>e['knot']+1e-9 and r['receipt_index']<e['receipt'] for e in arms) for r in wr)
    detail['native_sensor_checks']=sum(r.get('p43_sensor_checks',0) for r in wr)
    detail['loaded_stops']=[e for e in ev if e['event']=='loaded_stop']
    detail['actual_first_writes']=[dict(id=i,receipt=r['receipt_index'],sample=r['p43_sample'],effect=r['start_physics_s'],host_ns=r['apply_ns'],effective_ns=r['effective_activation_ns'],native_steps=r['native_steps'],mode=r['p43_mode']) for i,r in first.items()]
    primary=[(src[i]['target'],r['effective_activation_ns']) for i,r in first.items() if r['p43_mode'] in ('D1','MPC')]
    chains=[]
    for knot,ns1 in primary:
        if not chains or abs(knot-chains[-1][-1][0]-.050)>1e-8:chains.append([])
        chains[-1].append((knot,ns1))
    chain=max(chains,key=len,default=[])
    detail.update(longest=len(chain),unbroken_s=(chain[-1][1]-chain[0][1])/1e9 if chain else 0,primary_hz=stat([v for _,v in primary])['hz'],primary_count=len(primary),releases=sum(e['event']=='release' for e in ev),reserves=sum(e['event']=='reserve' for e in ev),max_gap=max(((b-a)/1e6 for a,b in zip(effects,effects[1:])),default=None))
    detail['full_task_hz']=len(first)/(z-start) if z>start else None
    register={r['receipt_index']:r for r in w['command_receipts']}
    actual_armed=[(src[e['id']],register[e['receipt']]) for e in arms if e['kind']!='BRAKE']
    detail['registration_age']=q([(r['effective_activation_ns']-w['epoch_ns'])/1e6-(e['source']-w['origin_physics_s'])*1000 for e,r in actual_armed])
    detail['host_suffix_age']=q([(max(r.get('owner_commit_host_ns',0),r['effective_activation_ns'])-w['epoch_ns'])/1e6-(src[i]['source']-w['origin_physics_s'])*1000 for i,r in first.items()])
    ref_age=[(r['effective_activation_ns']-w['epoch_ns'])/1e6-(src[r['p43_segment']]['source']-w['origin_physics_s'])*1000 for r in wr if r.get('p43_mode') in ('MPC','D1') and r['p43_segment'] in src]
    detail['follow_reference_age_ms']=q(ref_age)
    detail['reference_over100_follow']=sum(v>=100 for v in ref_age)
    owners=Counter()
    torque_mismatch=unowned=outside=0
    for step in w['native_states_evaluation_only']:
        if step['physical_interval_start_s']<start-1e-9:continue
        idx=step['command_id']
        r=register.get(idx,{})
        unowned+=int(not r.get('applied',False))
        owners[idx]+=1
        if r.get('command_torque_nm') is not None:
            torque_mismatch+=int(step['command_torque_nm']!=r['command_torque_nm'])
        if 'p43_end_step' in r:outside+=int(step['native_step_index']>=r['p43_end_step'])
    detail.update(unowned=unowned,actual_torque_mismatch=torque_mismatch,native_excess=outside,
                  positive_count_mismatch=sum(owners[r['receipt_index']]!=r['native_steps'] for r in wr),
                  phase_limit_violations=w['phase_limit_violations'],unsimulated_tail_ms=1000*w['current_backlog_s'])
    detail['rejections']=[e for e in ev if e['event'] in ('rejection','native_offset_reject','lease_failure')]
    if (d/'last_attempt43.json').exists():
        detail['last_attempt_error']=read(d/'last_attempt43.json').get('exception')
    if (out/'native/summary.json').exists():
        result=read(out/'native/summary.json')
        detail['phase_transitions']=[(v['from'],v['to']) for v in result.get('task',{}).get('phase_transitions',[])]
    if (out/'dense.npy').exists():
        dense=np.load(out/'dense.npy')
        f=np.linalg.norm(dense[:,1:4],axis=1)
        detail.update(mean_force=np.trapz(f,dense[:,0])/(dense[-1,0]-dense[0,0]),peak_force=max(f))
    detail['feedback_age']=q([(max(r.get('owner_commit_host_ns',0),r['effective_activation_ns'])-r['source_capture_ns'])/1e6 for r in wr])
    detail['strict55_activation_exceed']=sum((r['effective_activation_ns']-e['capture_ns'])/1e6>=55 for e,r in actual_armed)
    detail['strict55_first_exceed']=sum(age>=55 for age in normal_age)
    if req:
        # One causal request campaign, including its failed trailing attempts.
        # The fixed-fork exposure covers first requested knot to last knot + C.
        start_target=req[0]['target']
        end_target=req[-1]['target']+.050
        span=end_target-start_target
        good={r['p43_segment'] for r in first.values() if r['p43_mode'] in ('MPC','D1')}
        delivered=[e for e in req if e.get('staged_ns',math.inf)<e['target_ns']-5e6 and not e.get('error') and not e.get('invalid_result')]
        finished=[e for e in req if e.get('worker_end') and not e.get('error')]
        hit=[e['id'] in good for e in req]
        import itertools
        detail['campaign']=dict(span=span,requested=len(req)/span,finished=len(finished)/span,
            delivered=len(delivered)/span,takeover=len(good)/span,delivered_n=len(delivered),
            lost_fraction=1-sum(hit)/len(hit),missing_run=max((len(list(g)) for key,g in itertools.groupby(hit) if not key),default=0),
            intervals=stat([eff for knot,eff in primary]),continued_ms=steps['CONTINUE35']*.25,
            continued_fraction=steps['CONTINUE35']/max(1,steps['CONTINUE35']+steps['MPC']+steps['D1']),
            deadline_margin=q([(e['deadline_ns']-e['worker_end'])/1e6 for e in req if e.get('worker_end')]),
            capture_to_dispatch=q([(e['sent']-e['capture_ns'])/1e6 for e in req]),
            budget=q([(e['deadline_ns']-e['worker_start'])/1e6 for e in req if e.get('worker_start')]),
            commit_slack=q([(e['target_ns']-r['apply_ns'])/1e6 for e,r in actual_armed]))
    # Split out waypoint/terminal/HOLD. Keep failed tail requests in each
    # ordinary bout; count positive writes only if the sampled mode is ordinary.
    motion=[]
    active=[]
    for e in req:
        if e.get('mode') in ('WAYPOINT_RECOVERY','TERMINAL_CAPTURE','TERMINAL'):
            if active:motion.append(active)
            active=[]
        else:
            if active and e['target']-active[-1]['target']>.100001:
                motion.append(active)
                active=[]
            active.append(e)
    if active:motion.append(active)
    if motion:
        ids={e['id'] for g in motion for e in g}
        actual_ids={i for i,r in first.items() if i in ids and r['p43_mode'] in ('D1','MPC')}
        span=sum((g[-1]['target_ns']-g[0]['target_ns'])/1e9+.05 for g in motion)
        offers=[e for g in motion for e in g]
        ready=[e for e in offers if e.get('staged_ns',math.inf)<e['target_ns']-5e6 and not e.get('error') and not e.get('invalid_result')]
        done=[e for e in offers if 'worker_end' in e and not e.get('error')]
        following=[r for r in wr if r.get('p43_segment') in ids and r.get('p43_mode') in ('D1','MPC','CONTINUE35')]
        import itertools
        sequences=[[e['id'] in actual_ids for e in g] for g in motion]
        gaps=[(b-a)/1e6 for g in motion for seq in [[first[e['id']]['effective_activation_ns'] for e in g if e['id'] in actual_ids]] for a,b in zip(seq,seq[1:])]
        detail['ordinary']=dict(span=span,bouts=len(motion),requests=len(offers),finished=len(done),delivered=len(ready),used=len(actual_ids),
            rates=[count/span for count in (len(offers),len(done),len(ready),len(actual_ids))],
            write_hz=len(following)/span,missing=1-len(actual_ids)/len(offers),
            longest_missing=max([0]+[len(list(g)) for seq in sequences for hit,g in itertools.groupby(seq) if not hit]),
            gap_ms=q(gaps),continuation_ms=.25*sum(r['native_steps'] for r in following if r['p43_mode']=='CONTINUE35'),
            physical_ms=.25*sum(r['native_steps'] for r in following),
            dispatch_intervals=q([(b['sent']-a['sent'])/1e6 for g in motion for a,b in zip(g,g[1:])]))
    detail['expired_at_install']=sum(max(r.get('owner_commit_host_ns',0),r['effective_activation_ns'])-r['source_capture_ns']>=100e6 for r in wr)
    detail['lease_overrun_ms']=[(e['host']-w['epoch_ns'])/1e6-e['limit']*.25 for e in ev if e['event']=='lease_failure']
    for latch in [e for e in ev if e['event']=='brake_latch']:
        latch_ns=w['epoch_ns']+round((latch['time']-w['origin_physics_s'])*1e9)
        latch_ns=latch.get('host',latch_ns)
        detail['latch_ns']=latch_ns
        detail['late_results_after_latch']=[e['id'] for e in req if e.get('staged_ns',0)>latch_ns]
        detail['armed_after_latch']=[e['id'] for e in arms if e['sample']>=latch['time'] and e['kind']!='BRAKE']
    if (out/'native/summary.json').exists():
        summary=read(out/'native/summary.json')
        detail['failure_reason']=summary.get('task',{}).get('abort_reason') or summary.get('abort_reason')
    (d/'audit43.json').write_text(json.dumps(detail,indent=1,default=float))
    print(tag,detail['status'],detail['normal'],detail['window'],detail['fast']['hz'],detail.get('last_attempt_error'),flush=True)
if __name__=='__main__':
    for tag in sys.argv[1:]:stats(tag)

