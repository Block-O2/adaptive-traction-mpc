"""No retiming. The only data origin is this run's monotonic clock."""
from evidence import source_for
import numpy as np,os,sys,json,csv,itertools
from pathlib import Path
out=Path(os.environ['CL_RUN'])
def rows(p):
    return list(csv.DictReader(p.open())) if p.is_file() else []
def write(p,seq):
    if not seq:return
    with p.open('w',newline='') as h:
        w=csv.DictWriter(h,fieldnames=list(dict.fromkeys(k for x in seq for k in x)))
        w.writeheader();w.writerows(seq)
def stat(tag,name,z):
    if not len(z):return
    record=dict(tag=tag,metric=name,n=len(z),mean=np.mean(z))
    record.update(zip(('min','p50','p95','p99','max'),np.percentile(z,[0,50,95,99,100])))
    summary.append(record)
def runs(tag,name,z):
    if not len(z):return
    a=np.array(z,dtype=bool)
    n=np.flatnonzero(~a)
    longest=lambda v:max([len(list(b)) for i,b in itertools.groupby(a) if i==v]+[0])
    counts.append(dict(tag=tag,metric=name,n=len(z),passes=a.sum(),frac=a.mean(),
                  first=int(n[0]) if n.size else None,prefix=int(n[0]) if n.size else len(z),
                  max_ok=longest(True),max_fail=longest(False)))
def run(tag):
    src=source_for(tag)
    info=json.loads((src/'grid.json').read_bytes());result=json.loads((src/'D_RESULT.json').read_bytes())
    m=result['m'];E=info['epoch'];mode=info['mode']
    trace=rows(src/'latency.csv');steps=np.load(src/'native_clocks.npy');jobs=rows(src/'plans.csv')
    t=np.array([int(x['begin_ns']) for x in trace])
    rolling=[];first=0
    for last in range(1,len(t)):
        while first<last-1 and t[last]-t[first+1]>=1_000_000_000:first+=1
        if t[last]-t[first]>=990_000_000:rolling.append((t[last]-t[first])/(last-first)/1e6)
    stat(tag,'fast_service_gap_ms',np.diff(t)*1.e-6)
    stat(tag,'rolling_1s_ms',rolling)
    stat(tag,'interval_ms',np.diff([int(x['source_ns']) for x in trace])*1e-6)
    assert np.all(steps[:,1]>=steps[:,0]) and np.all(steps[:,2]>=steps[:,1])
    stat(tag,'native_us',(steps[:,2]-steps[:,1])*1e-3)
    if np.any(steps[:,0]):stat(tag,'native_lag_ms',(steps[:,1]-steps[:,0])*1e-6)
    jby={int(j['k']):j for j in jobs}
    for idx in ['ready_ms','solve_ms','proof_ms']:
        stat(tag,idx,[float(j[idx]) for j in jobs if j[idx]])
    if jobs:
        runs(tag,'original_static',[float(j['ready_ms'])<=float(j['cut_ms']) for j in jobs])
        runs(tag,'review_by_grid',[int(j['static'])<=E+5000000*int(j['k']) for j in jobs])
    outrows=[]
    for i,r in enumerate(trace):
        assert int(r['k'])==i
        def g(k):return int(r[k]) if r.get(k) else None
        if i==len(trace)-1 and not g('candidate_ns') and not r.get('fault'):break
        M=g('release_ns');D=g('deadline_ns')
        expect=E+i*5000000
        assert M==expect and D==expect+m*250000
        n=g('n')
        val=dict(k=i,n=n,phase=r['phase'],kind=r['kind'],class_='entry' if i==0 else 'activation' if i in jby else 'steady',
              owner=r['owner'],mode=mode,is_late_context=r.get('first_diagnostic'),reason=r.get('fault',''))
        def duration(b,a):
            return (g(b)-g(a))*1e-6
        for name,st,en in [('acquire','read_start','source_ns'),('source_lag','release_ns','source_ns'),
           ('start_lag','release_ns','begin_ns'),('observer','begin_ns','observer_ns'),('trace_task','observer_ns','dispatch_ns'),
           ('plan','dispatch_ns','planned_ns'),('context','planned_ns','static_ns'),('stop','static_ns','stop_ns'),
           ('d5','stop_ns','d5_ns'),('d5_cpu','d5_cpu_start','d5_cpu_end'),('predict','d5_ns','candidate_ns'),
           ('join','candidate_ns','predecessor_ns'),('vetoread','predecessor_ns','veto_read_ns'),
           ('gate','final_ns','prewrite_ns'),('validate','veto_read_ns','prewrite_ns'),
           ('write','writer_ns','available_ns'),('transaction','available_ns','ack_ns'),
           ('to_ready','source_ns','candidate_ns'),('to_ack','source_ns','ack_ns'),('to_end','source_ns','end_ns'),
           ('old_done','release_ns','parent_end_ns'),('abs_candidate','release_ns','candidate_ns'),
           ('abs_stop','release_ns','stop_ns'),('abs_write','release_ns','available_ns'),
           ('abs_ack','release_ns','ack_ns'),('abs_native','release_ns','native_end_ns'),
           ('abs_end','release_ns','frame_end_ns'),('slack_before','prewrite_ns','deadline_ns'),
           ('slack_ack','ack_ns','deadline_ns')]:
            if g(st) is not None and g(en) is not None:val[name]=duration(en,st)
        if g('frame_end_ns') and g('cpu_until_frame_end'):
            val['thread_ms']=g('cpu_until_frame_end')*1e-6
            val['wall_minus_cpu']=duration('frame_end_ns','begin_ns')-val['thread_ms']
        sub=steps[20*i:20*i+20]
        if len(sub):
            val['native_active']=np.sum(sub[:,2]-sub[:,1])*1e-6
            val['native_finish']=(sub[-1,2]-M)*1e-6
            if len(sub)>=m:
                val['last_parent_start']=(sub[m-1,1]-M)*1e-6
                val['last_parent_finish']=(sub[m-1,2]-M)*1e-6
            if g('candidate_ns'):
                val['actual_overlap']=np.sum(np.maximum(0,np.minimum(sub[:,2],g('candidate_ns'))-np.maximum(sub[:,1],g('begin_ns'))))*1.e-6
        if g('available_ns') is not None:
            step=max(int(r.get('stage_step') or n+m-1),info['origin']+(g('available_ns')-E+249999)//250000)
            Q=E+(step-info['origin'])*250000-g('available_ns')
            if mode!='science':
                assert g('availability_step')==step and g('quantization_ns')==Q
                val.update(Q=Q,missed_native=step-n-m,covered=step==n+m and 0<=Q<=250000,
                       ack_before_effect=bool(g('ack_ns') and g('ack_ns')<=D))
            if len(sub)>m:
                if g('restore_ns'):
                    assert sub[m,1]>=g('ack_ns')>=g('installed_ns')>=g('authorized_ns')>=g('veto_source_ns')>=sub[m-1,2]
                    assert sub[m-1,1]>=g('restore_ns')>=g('available_ns')>=g('writer_ns')>=g('candidate_ns')
                    val.update(
                        arm_from_release=duration('arm_ns','release_ns'),
                        commit_after_grid=duration('installed_ns','deadline_ns'),
                        permit_after_grid=duration('authorized_ns','deadline_ns'),
                        post_last_veto=duration('authorized_ns','parent_end_ns'),
                        paired_gate=duration('installed_ns','veto_source_ns'),
                        stage_release_late=duration('writer_ns','deadline_ns')+.25,
                        stage_to_ack=duration('ack_ns','available_ns'),
                        install_us=duration('installed_ns','authorized_ns')*1000,
                        command_stage_us=duration('restore_ns','writer_ns')*1000,
                        old_step_after_available=duration('parent_end_ns','available_ns'))
                    assert g('arm_ns')>=sub[m-2,2]
                else:assert sub[m,1]>=g('ack_ns')>=g('available_ns')>sub[m-1,2]
        j=jby.get(i)
        val.update(old_stop=bool(g('stop_ns') and g('stop_ns')-M<=3600000),
           old_candidate=bool(g('candidate_ns') and g('candidate_ns')-M<=4500000),
           old_ack=bool(g('ack_ns') and g('ack_ns')-M<=4980000),
           on_time_fast=bool(g('ack_ns') and g('ack_ns')-M<=5000000),
           on_time_native=bool(len(sub)==20 and sub[-1,2]<=M+5000000),
           static=not j or float(j['ready_ms'])<=float(j['cut_ms']))
        if mode!='science':
            val['software_c1b']=val.get('covered',False) and not r.get('fault','') and len(sub)==20
        val.update(joint=val['on_time_fast'] and val['on_time_native'],
                   joint4=val['on_time_fast'] and val['on_time_native'] and val['old_candidate'] and val['static'])
        outrows.append(val)
    write(out/(tag+'.csv'),outrows)
    for name in dict.fromkeys(x for v in outrows for x in v):
        a=[(i,v[name]) for i,v in enumerate(outrows) if name in v]
        if not len(a) or name in ('k','n','phase','kind','owner','class_','mode','reason','is_late_context'):continue
        if isinstance(a[0][1],(bool,np.bool_)):runs(tag,name,[x for i,x in a])
        else:
            stat(tag,name,[x for i,x in a])
            for cls in ('steady','activation'):
                stat(tag,cls+'_'+name,[x for i,x in a if outrows[i]['class_']==cls])
    if outrows:
        print(tag,mode,result['status'],len(outrows),info['first_failure'],round(np.mean(np.diff(t))*1e-6,4) if len(t)>1 else None)
if __name__=='__main__':
    counts=[];summary=[]
    for tag in sys.argv[1:]:run(tag)
    write(out/'counts.csv',counts);write(out/'performance.csv',summary)
