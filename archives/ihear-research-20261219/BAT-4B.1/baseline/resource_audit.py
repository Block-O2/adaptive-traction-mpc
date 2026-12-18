"""Load and timing attribution. No attribution to unobserved external jobs."""
from host_exact import *
from collections import Counter
def per(a,b):
    def xp(d):
        return np.array([list(map(int,x.split()[1:9])) for x in d['stat'][1:]],float)
    dt=xp(b)-xp(a)
    return (dt[:,0]+dt[:,1]+dt[:,2]+dt[:,5:].sum(axis=1))/np.maximum(1.,dt.sum(axis=1))
def timing(t):
    p=source_for(t)
    a=get(p,'host');b=get(p,'end_host')
    v=per(a,b)
    front=read(p,'front')[:-1]
    task=read(p,'latency')[:-1]
    x=get(p,'front')
    E=x['epoch'];n=x['n']
    active=np.vstack([np.load(p/'front_time.npy'),np.load(p/'native_clocks.npy')])
    conf=(p/'arguments').read_text().split();acc=next((s for s in conf if s.startswith('cpu=')),None)
    if acc:c=list(map(int,acc[4:].split(',')))
    else:c=[31,29,27]
    first=active[0,1];finished=active[-1,2]
    pairs=read(p,'plans')
    assert E<=first<=finished and len(active)==20*(len(front)+len(task))
    rows=[];prev=None
    for i,r in enumerate(front+task):
        s=i*20;R=E+s*h;D=R+T
        native=active[s:s+20,:];taskrun=i>=len(front)
        u={k:int(f) for k,f in r.items() if f and f.isdigit()}
        begin=u['begin_ns' if taskrun else 'start'];submitted=u['offered_ns']
        cpu=u['candidate_cpu' if taskrun else 'ready_cpu']-u['thread_start' if taskrun else 'cpu']
        candidate=u['candidate_ns' if taskrun else 'ready_ns'];A=u['available_ns']
        backup=u.get('stop_ns',0)
        late=A>D
        t0=native[:,0]
        after=native[:,1]-native[:,0]
        service=native[18,2]
        residual=0 if prev is None else max(0,prev['ack']-R)
        obs=max(begin-R,0)
        if late:
            if begin>D:why='begin_after_deadline'
            elif submitted>D:
                if cpu>T:why='candidate_CPU_over_5'
                elif candidate-begin>T:why='candidate_wall_over_5'
                elif candidate<=D:why='check_or_offer'
                elif residual>0 and submitted-max(R,prev['ack'])<=T:why='predecessor_or_veto'
                elif candidate-begin<=T:why='release_lag'
                else:why='other'
            elif service>D:why='old_step_or_scheduling'
            elif u['writer_ns']>D:why='writer_started_late'
            else:why='writer_cost'
        else:why='ok'
        last=i and prev['late']
        val=dict(tag=t,i=i,k=i-len(front),part=r['phase'] if taskrun else r['stage'],late=int(late),
           lead=int(late and not last),why=why,ack=u['ack_ns'],residual_ms=residual/M,
           begin_ms=(begin-R)/M,cpu_ms=cpu/M,wall_ms=(candidate-begin)/M,
           sleep_or_unobserved_ms=(candidate-begin-cpu)/M,offered_ms=(submitted-R)/M,A_ms=(A-R)/M,
           parent_step19_start_ms=(native[18,1]-R)/M,parent_step19_end_ms=(service-R)/M,substep_max_lag_ms=np.max(after)/M,
           monitor_max_ms=max(native[:,2]-native[:,1])/M,steps_delayed=sum(after>h),STOP_ms=(backup-R)/M if backup else None,
           minor_faults=u.get('minflt'),major_faults=u.get('majflt'),involuntary=u.get('nivcsw'),voluntary=u.get('nvcsw'))
        prev=val;rows.append(val)
    miss=[r for r in rows if r['late']];lead=[r for r in miss if r['lead']]
    table(t+'_late',miss)
    z=[((max(float(r['ws']),float(r['we']))-int(r['ws']))/M) for r in pairs]
    u=[r['cpu_ms'] for r in rows[len(front):]]
    f=[r['cpu_ms'] for r in rows[:len(front)]]
    return dict(tag=t,main=c[0],worker=c[1],actor=c[2],seconds=(finished-E)/1.e9,pacing_wall=(b['time_ns']-a['time_ns'])/1.e9,
            vcpu_busy=sum(v),main_fraction=v[c[0]],worker_fraction=v[c[1]],actor_fraction=v[c[2]],
            max_elsewhere=max(x for i,x in enumerate(v) if i not in c),load=float(a['load'].split()[0]),
            free_gib=int(next(k for k in a['memory'] if k.startswith('MemAvailable')).split()[1])/2**20,
            reported_MHz=float(a['mhz'][c[0]].split(':')[-1]),worker_p95=np.percentile(z,95),worker_max=np.max(z),
            acquisition_entry=rows[0]['offered_ms'],recovery=rows[1425]['offered_ms'],bridge=rows[1433]['offered_ms'],
            TASK=rows[len(front)]['offered_ms'],front_med=np.median(f),task_med=np.median(u),task_p95=np.percentile(u,95),
            task_max=max(u),late=len(miss),front_late=sum(x['k']<0 for x in miss),leaders=len(lead),
            max_backlog_ms=max(x['substep_max_lag_ms'] for x in rows),
            total_cpu_over_5=sum(x['cpu_ms']>5 for x in rows),first_cpu_over_5=sum(x['cpu_ms']>5 for x in lead),
            task_involuntary=sum(x['involuntary'] or 0 for x in rows),task_major_faults=sum(x['major_faults'] or 0 for x in rows),
            causes=json.dumps(Counter(x['why'] for x in lead),sort_keys=True))
if __name__=='__main__':
    x=[]
    for tag in sys.argv[1:]:
        x.append(timing(tag));table('resources',x)
        print(tag,x[-1]['late'],x[-1]['leaders'],x[-1]['causes'])
