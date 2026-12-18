"""Joint time ledger, not new PASS criteria. Includes every late frame."""
from evidence import source_for
import sys,os,csv,json
from pathlib import Path
from collections import Counter
import numpy as np
out=Path(os.environ['CL_RUN'])
def read(d,f):return list(csv.DictReader((d/(f+'.csv')).open()))
def table(fn,a):
    if not a:return
    with (out/(fn+'.csv')).open('w') as f:
        b=csv.DictWriter(f,fieldnames=list(a[0]));b.writeheader();b.writerows(a)
def stats(t,s,k,x):
    a=np.array(x)
    return dict(tag=t,part=s,name=k,n=len(a),avg=a.mean(),p50=np.median(a),p95=np.percentile(a,95),
                  p99=np.percentile(a,99),peak=a.max(),min=a.min())
def analyze(tag):
    d=source_for(tag)
    raw=json.loads((d/'front.json').read_text());m=raw['m'];E=raw['epoch']
    assert raw['mode']=='diagnostic'
    v=np.load(d/'front_time.npy');w=np.load(d/'native_clocks.npy')
    n=len(v);outcome=[];q=[]
    assert raw['n']==n
    tf=read(d,'front')[:-1];tt=read(d,'latency')
    if not tt[-1]['candidate_ns']:
        assert not tt[-1]['available_ns'] and not tt[-1]['ack_ns'] and int(tt[-1]['n'])==len(v)+len(w)
        tt=tt[:-1]
    for i,r in enumerate(tf+tt):
        b=i>=len(tf)
        val={k:int(z) for k,z in r.items() if z and z.lstrip('-').isdigit()}
        step=i*20;e=step+m;j=val.get('stage_step',e-1)-1
        if b:j-=n
        assert step==val['n' if b else 's']
        release=E+step*250000;D=release+m*250000
        t=w if b else v;end=int(t[j,2])
        start=val['begin_ns' if b else 'start']
        cand=val['candidate_ns' if b else 'ready_ns']
        join=val['stage_join_ns' if b else 'returned_ns']
        cpu=val['candidate_cpu' if b else 'ready_cpu']-val['thread_start' if b else 'cpu']
        app=val['available_ns'];ack=val['ack_ns'];arm=val['arm_ns' if b else 'prewrite_ns']
        wr=val['writer_ns'];read_ns=val['source_ns']
        assert val['deadline_ns' if b else 'deadline']==D and arm<=wr<=app<=ack and end<=arm
        part=r['phase'] if b else r['stage']
        request=val.get('offered_ns',cand)
        assert request<=arm and request>=cand
        joined=arm if 'native_port' in val else join
        over=app>D;cause='covered'
        if over:
            if cand>D:
                if start>=D:cause='entered_after_D'
                elif cpu>m*250000:cause='control_cpu'
                elif cand-start>m*250000:cause='inside_service'
                elif start-release>max(100000,cand-D):cause='late_start'
                else:cause='service_margin'
            elif request>D:cause='precheck'
            elif end>D:cause='physics'
            elif joined>D:cause='join'
            elif arm>D:cause='arm'
            else:cause='writer'
        z=outcome[-1] if outcome else None
        late_begin=(start-release)*1e-6
        carry=(max(0,z['ack']) if z else 0.)
        micro=lambda k:round(k/1.e6,6)
        rec=dict(tag=tag,i=i,s=step,e=e,part=part,task=int(b),k=val.get('k'),miss=int(over),direct=cause,
            pred_miss=bool(z and z['miss']),prior_after_grid=carry,
            source=micro(read_ns-release),begin=micro(start-release),active=micro(cpu),inside=micro(cand-start),
            wait=micro(cand-start-cpu),ready=micro(cand-release),staged_after=micro(end-release),
            join_over=micro(joined-max(end,request)),arm_over=micro(request-cand+arm-joined),to_armed=micro(arm-release),
            arm_submit=micro(request-cand),dispatch=micro(val['dispatch_ns']-release) if 'dispatch_ns' in val else 0.,
            port=val.get('native_port',-1),resume_delay=micro(join-val['restore_ns']) if 'native_port' in val else 0.,
            brake=micro(val.get('stop_ns',release)-release),
            control_in=micro(val.get('candidate_ns',cand)-val.get('dispatch_ns',start)),
            in_cpu=micro(cpu),veto=micro(ack-(val['parent_end_ns'] if b else val['parent_end'])),
            old_work=micro(end-val.get('dispatch_ns',start)),
            writer=micro(app-wr),after_arm=micro(app-arm),q_budget=micro(D-app),
            ack=micro(ack-D),d5=micro(val.get('d5_cpu_end',0)-val.get('d5_cpu_start',0)),
            switching=int(b and r['review_ns']!=''),plan=int(bool(r.get('plan'))))
        outcome.append(rec)
    for group in ['FRONT','TASK','ACTIVATION','REGULAR','ALL']:
        a=[v for v in outcome if group=='ALL' or group=='FRONT' and not v['task'] or group=='TASK' and v['task']
           or group=='ACTIVATION' and v['switching'] or group=='REGULAR' and v['task'] and not v['switching']]
        if not a:continue
        for k in list(a[0])[10:]:
            q.append(stats(tag,group,k,[r[k] for r in a]))
        late=[z for z in a if z['miss']]
        if group in ('FRONT','TASK'):
            print(tag,group,len(late),len(a),Counter(r['direct'] for r in late),'islands',sum(not r['pred_miss'] for r in late))
            print('p50 p95 p99',[(r['name'],*(round(r[k],3) for k in ('p50','p95','p99'))) for r in q if r['part']==group and r['name'] in ('active','ready','staged_after','join_over','ack')])
    table(tag+'_windows',outcome)
    return q
if __name__=='__main__':
    a=[]
    for t in sys.argv[1:]:a+=analyze(t)
    table('components',a)
