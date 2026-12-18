"""Reconstruct active TASK writes, plan receipts and native step ownership."""
import json,gzip,math,statistics as st,sys
from collections import Counter
from pathlib import Path
R=Path(__file__).resolve().parent
def load(p):return json.load(gzip.open(p,'rt') if p.suffix=='.gz' else p.open(encoding='utf8'))
def q(v):
    s=sorted(v)
    def p(k):
        i=(len(s)-1)*k;l=int(i)
        return s[l]+(s[min(l+1,len(s)-1)]-s[l])*(i-l)
    return [round(p(k),4) for k in (.5,.95,.99,1.)] if s else None
def stat(ns):
    v=[(b-a)/1e6 for a,b in zip(ns,ns[1:])]
    j=0;roll=[]
    for i,t in enumerate(ns):
        while j<i and t-ns[j+1]>=1e9:j+=1
        if t-ns[j]>=1e9:roll.append((t-ns[j])/(i-j)/1e6)
    return dict(n=len(ns),hz=round(1000/st.mean(v),3) if v else None,p=q(v),over10=sum(g>10 for g in v)/len(v) if v else None,roll=max(roll,default=None))
def host(tag):
    d=R/'measurements'/tag;w=load(d/'wall.json.gz')
    ph=w['phase_boundaries'][-1]
    if ph['phase']!='TASK': return dict(status='PRE_TASK',phase=ph['phase'])
    e=load(d/'execution.json');b=e['args']['arm']=='B';out=(R/'B' if b else R/'controller/runs')/tag
    a,z=ph['start_physics_s'],ph['end_physics_s'];dur=z-a
    t0=w['epoch_ns']+round((a-w['origin_physics_s'])*1e9)
    t1=t0+round(dur*1e9)
    wr=[r for r in w['command_receipts'] if r.get('applied') and r.get('apply_ns') and a-1e-10<=r['start_physics_s']<z-1e-10]
    if b:
        raw=out/'native/runtime_artifacts.json.gz'
        artifact=load(raw)
        req=[r for r in artifact['requests'] if r['stage']=='TASK']
        del artifact
        summary=load(out/'native/summary.json')
        status=summary['status'];reason=summary.get('abort_reason') or summary.get('task',{}).get('abort_reason')
        trace=[];dec=[];ow=[]
    else:
        s=load(out/'run.json');status=s.get('status');reason=s.get('reason')
        if not (out/'D_TRACE.json').exists():return dict(status=status,reason=reason,phase='NO_TRACE')
        trace=load(out/'D_TRACE.json');dec=load(out/'D_DECISIONS.json');ow=load(out/'D_NATIVE_OWNERSHIP.json')
        req=[r for r in load(out/'native_metrics.json')['requests'] if r['stage'].startswith('STAGE1G')]
    plan={r['request_id']:r for r in req}
    mpc={r['request_id'] for r in dec if r.get('normal_plan_applied') and r['mode']=='MPC'}
    normal=[r for r in ow if r['request'] in mpc and r['receipt_object'].get('applied') and r['receipt_object']['native_steps']>0]
    ages=[(r['receipt_object']['effective_activation_ns']-plan[r['request']]['sensor_capture_ns'])/1e6 for r in normal]
    commits=[r['receipt_object']['effective_activation_ns'] for r in normal]
    ns=[r['apply_ns'] for r in wr]
    counts=Counter(r.get('control_kind') or 'UNASSIGNED' for r in trace if 'receipt_index' in r)
    reg=load(out/'scheduled.json') if (out/'scheduled.json').exists() else []
    real=[v for v in reg if v.get('receipt') is not None]
    mreq=req if b else [r for r in req if r['stage'] in ('STAGE1G_P42_START','STAGE1G_P4_ASYNC')]
    ipc=load(d/'ipc.json') if (d/'ipc.json').exists() else []
    ticks={int((t-w['epoch_ns'])//5_000_000) for t in ns}
    grids=max(1,math.ceil((z-w['origin_physics_s'])/.005-1e-7)-math.ceil((a-w['origin_physics_s'])/.005-1e-7))
    byindex={r['receipt_index']:r for r in wr}
    steps=Counter()
    for t in trace:
        if t.get('receipt_index') in byindex:steps[t.get('control_kind') or 'UNASSIGNED']+=byindex[t['receipt_index']]['native_steps']
    calls=load(out/'exclusive.json') if (out/'exclusive.json').exists() else {}
    ipc_p={k:q([r[k] for r in ipc]) for k in ('serialize_ms','dispatch_ms','worker_ms','return_ms')}
    allages=[(r['conservative_activation_ns']-r['sensor_capture_ns'])/1e6 for r in req if r.get('outcome')=='ACTIVATED' and r.get('conservative_activation_ns')]
    return dict(status=status,reason=reason,dur=dur,fast=stat(ns),quant=q([(r['effective_activation_ns']-r['apply_ns'])/1e6 for r in wr]),
        expired=sum(max(r['effective_activation_ns'],r['apply_ns'])-r['source_capture_ns']>=100e6 for r in wr),
        missing=max(0,1-len(ticks)/grids),backlog=w['maximum_backlog_s']*1000,normal=len(normal),commit_p=stat(commits),
        rates=[len(mreq)/dur,sum(r.get('compute_finish_ns',t1+1)<=t1 and 'worker_exception' not in r for r in mreq)/dur,len(normal)/dur,len(ns)/dur],
        request_gap=stat([r['request_ns'] for r in mreq]),worker_gap=stat(sorted(r['compute_finish_ns'] for r in mreq if 'worker_exception' not in r and r.get('compute_finish_ns',t1+1)<=t1)),
        age=q(ages),all_age=q(allages),receipts=counts,native_mode_steps=steps,task_steps=round(dur/.00025),
        outcomes=dict(Counter(r['outcome'] for r in mreq)),rejects=dict(Counter(r['reject'] for r in reg if 'reject' in r)),
        receipt_ids=[r['receipt'] for r in normal],phases=dict(Counter(t.get('phase') for t in trace)),
        host_consume_delay=q([(r['native_consume_ns']-r['target_ns'])/1e6 for r in real]),
        measured_command=q([(r['ready_ns']-r['check_ns'])/1e6 for r in reg if 'ready_ns' in r]),
        ready_slack=q([(r['target_ns']-r['ready_ns'])/1e6 for r in reg if 'ready_ns' in r]),
        ipc=ipc_p,exclusive=calls,
        ipc_errors=dict(Counter(r['error'] for r in ipc if r['error'])),speculative_late=sum(r.get('compute_finish_ns',0)>t1 for r in mreq),
        successful_chain=[r for r in real if r.get('request') is not None],
        actual_writes_motion=sum(bool(any(abs(v)>1e-12 for v in r.get('dq_ref_rad_s',[]))) for r in wr),
        requests=[{k:r.get(k) for k in ('stage','request_id','compute_ms','outcome','reason','source_sample_time_s')} for r in req])
if __name__=='__main__':
    f=R/'measurements/host_summary.json'
    out=load(f) if f.exists() else {}
    for p in sorted((R/'measurements').glob('*/wall.json.gz')):
        tag=p.parent.name
        if tag not in out:out[tag]=host(tag);f.write_text(json.dumps(out,indent=1),encoding='utf8')
    for tag,x in out.items():print(tag,x['status'],x.get('normal'),x.get('fast',{}).get('hz'),x.get('reason'))

