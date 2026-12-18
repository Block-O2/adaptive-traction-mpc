"""Evidence audit. No simulation is run. Only reads existing B.1, P0 and the raw outputs."""
from metrics import *
from build import old,new,once,listing
import platform,subprocess
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def sources():
    import scipy,mujoco
    parent=B.parent/'BAT-4B.1';prev=B.parent/'BAT-4B.2-P0'
    inp=[]
    for x in read(prev/'tables/inputs.csv'):
        loc,rel=x['member'].split('/',1)
        p=(B.parent if loc=='workspace' else Path('/') if loc=='linux' else B/loc)/rel
        inp.append(dict(member=x['member'],use=x['use'],bytes=x['bytes'],expected=x['sha256'],current=sha(p) if p.is_file() else 'missing'))
    write('inputs',inp)
    assert len(inp)==353 and all(x['expected']==x['current'] for x in inp)
    for n in ('final','providers'):assert listing(parent/n)==listing(B/n)==listing(prev/n)
    tr=listing(prev/'traced')
    tr0=listing(B/'traced')
    assert tr0.keys()==tr.keys() and [x for x in tr if tr0[x]!=tr[x]]==['lane.cpp']
    assert once((prev/'traced/lane.cpp').read_text(),old,old+'\n            z[0]=nanosec();')==(B/'traced/lane.cpp').read_text()
    for a,b in [('final','spin'),('traced','spintrace')]:
        a0=listing(B/a);b0=listing(B/b)
        assert a0.keys()==b0.keys() and [x for x in a0 if a0[x]!=b0[x]]==['lane.cpp']
        assert once((B/a/'lane.cpp').read_bytes().decode(),old,new)==(B/b/'lane.cpp').read_bytes().decode()
    assert sha(B/'scripts/observe.py')==sha(prev/'scripts/observe.py')
    env=dict(python=sys.version,python_path=sys.executable,interpreter=str(Path(sys.executable).resolve()),
        platform=platform.platform(),machine=platform.machine(),mujoco=mujoco.__version__,mujoco_root=str(mujoco.__file__),
        numpy=np.__version__,scipy=scipy.__version__,gxx=subprocess.check_output(['g++','--version'],text=True).splitlines()[0])
    (B/'env/runtime.json').write_text(json.dumps(env,indent=2))
    assert env==obj(prev/'env','runtime.json')
    print('P0 inputs, software, observer and single code difference confirmed',flush=True)
    return len(inp)
def audit():
    deps=sources()
    records=metadata()
    assert len(records)==56 and len(set(x['tag'] for x in records))==56
    checks={v['tag']:v for v in read(T/'verification.csv')}
    phases=[];rows=[];failures=[];order=[]
    names=['scienceA','scienceB']+[v['tag'] for v in records]
    assert all(t in checks for t in names)
    baseline=json.loads((B.parent/'BAT-4B.1/checks/final01/verdict.json').read_text()) if (B.parent/'BAT-4B.1/checks/final01/verdict.json').is_file() else {}
    for t in names:
        p=R/t;out=obj(p,'observer.json');s=obj(p,'shutdown.json')
        variant,tag,entry,m,maxk,a,b,mode,*opts=(p/'arguments').read_text().split()
        assert (t,entry,m,maxk,a,b,opts[-1])==(tag,'controller','20','3000','9','10','cpu=15,23,10')
        expected={'scienceA':'final','scienceB':'spin'}.get(t,('spintrace' if t.endswith('b') else 'traced') if t.startswith('t') else ('spin' if t.startswith('y') and t.endswith('b') else 'final'))
        assert variant==expected
        assert (p/'exit').read_text().strip()=='0' and out['returncode']==0
        assert out['observer_affinity']==[6]
        assert not s['active'] and not s['buffer'] and not s['unknown'] and not s['slot'] and s['closed'] and s['new_steps']==0
        assert s['reaped'] and s['lane_closed'] and s['executor_closed'] and not s['extra_threads'] and s['fd']==-1
        if s['revoked'] is None:
            assert s['first'] and s['step']<=40960 and not obj(p,'front.json')['task']
        else:assert s['revoked'] and s['denial']=='WATCHDOG'
        assert obj(p,'wake_policy.json')==dict(width=1,closing_steps=1,spare=[],added_wait_bound_us=0)
        code=(B/variant/'lane.cpp').read_text()
        if mode=='science':
            assert opts==['mirror','oracle','cpu=15,23,10']
            code=once(code,'// Optional in the private frozen simulation.','#define CHECK_REUSE\n// Optional in the private frozen simulation.')
        else:assert opts==['cpu=15,23,10']
        assert (p/'compiled_span.cpp').read_text()==code
        trace='trace' in variant
        assert trace==(p/'sched.request').exists()==(p/'sync.npy').exists()==(p/'pacing.npy').exists()
        h=obj(p,'host.json')
        assert h['affinity']==[15] and h['mu']=='3.10.0'
        z=dict(tag=t,variant=variant,mode=mode,pid=out['pid'],start=out['start'],end=out['end'],observed_cpu=out['observer_affinity'][0],
               compiled=sha(p/'compiled_span.cpp'),source=sha(B/variant/'lane.cpp'),observer=sha(B/'scripts/observe.py'),
               traced=int(trace),steps=s['step'],first=s['first']['message'] if s['first'] else '',revoked=s['revoked'],closed=s['closed'],
               extra_steps=s['new_steps'],last_receipt_steps=s['last_receipt_steps'],secondary=len(s['secondary']))
        verdict=checks[t]
        assert verdict['exact_prefix']=='True' and verdict['closed']=='True'
        if int(verdict['n'])==88840:assert verdict['fields']=='47' and verdict['sha']==checks['scienceA']['sha']
        if mode=='science':
            assert verdict['passed']=='18'
        else:
            raw=obj(p,'front.json');E=raw['epoch'];c=clocks(p)
            assert np.all(c[:,0]==E+np.arange(len(c))*H) and np.all(c[:,1]>=c[:,0])
            if (p/'grid.json').exists():
                g=obj(p,'grid.json')
                assert g['global_epoch']==g['original_clock_ns']==E and g['epoch']==E+40960*H and g['mode']==mode
            sources0=[];readings=[];acks=[];prewrites=[];observations={}
            for file,source_key,timestamp,read_key in [('front.csv','s','nominal','physical_read_ns'),('latency.csv','n','release_ns','veto_source_ns')]:
                if not (p/file).is_file():continue
                for v in read(p/file):
                    n=d(v.get(source_key));r=E+n*H;D=r+P
                    if v.get('source_ns'):
                        at=int(v['source_ns'])
                        assert at>=r and (not n or at>=c[n-1,2])
                        assert observations.setdefault(n,at)==at
                        sources0.append(at-r)
                    if v.get(timestamp):assert int(v[timestamp])==r
                    if v.get(read_key):
                        t0=int(v[read_key]);assert t0>=max(D,c[n+19,2]);readings.append(t0-D)
                    if v.get('writer_ns'):assert int(v['writer_ns'])>=D-H+1
                    if v.get('available_ns'):
                        av=int(v['available_ns']);assert av>D-H and int(v['availability_step'])==max(n+19,(av-E+H-1)//H)
                        if mode=='enforce' and v.get('ack_ns'):assert av<=D
                        prewrites.append(av-D)
                    if v.get('ack_ns'):
                        ack=int(v['ack_ns']);assert ack>=int(v['installed_ns'])>=D
                        if n+20<len(c):assert ack<=c[n+20,1]
                        acks.append(ack-D)
            assert not trace or obj(p,'sched.ready')['at']<E
            z.update(epoch=E,min_start_ns=int(min(c[:,1]-c[:,0])),min_sample_ns=min(sources0),min_veto_read_ns=min(readings or [0]),
                     unique_samples=len(observations),confirmed=len(acks),prewrites=len(prewrites),early_step=int((c[:,1]<c[:,0]).sum()),
                     early_observation=sum(v<0 for v in sources0),end_capture=obj(p,'sched.finished')['at'] if trace else 0)
        order.append(z)
    order.sort(key=lambda x:x['start'])
    for a,b in zip(order,order[1:]):
        assert a['end']<b['start']
        assert not a.get('end_capture') or a['end_capture']<b['start']
    write('audit',order)
    pairs=read(T/'pairs.csv');assert len(pairs)==28
    for k,n in [('aa',4),('ab',8),('trace',2)]:
        for mode in ('diagnostic','enforce'):
            arms=[r['order'] for r in pairs if r['series']==k and r['mode']==mode]
            assert len(arms)==n and arms.count('AB')==arms.count('BA')
    kernel=read(T/'kernel.csv');tt=read(T/'trace_runs.csv')
    assert len(kernel)==len(tt)==8 and all(int(q['dropped'])==0 for q in kernel)
    assert all(int(q['early'])==int(q['policy_mismatch'])==0 for q in tt)
    summary=dict(input_count=deps,software_equal=True,single_source_predicate=True,arm_order_balanced=True,serial=True,
       raw_labels=len(names),scored=[checks[k]['passed'] for k in ['scienceA','scienceB']],
       full_47=sum(checks[k]['fields']=='47' for k in names),compared_prefix=len(names),full_sha=checks['scienceA']['sha'],
       timed_steps=sum(q['steps'] for q in order if q['mode']!='science'),timed_samples=sum(q.get('unique_samples',0) for q in order),
       early_steps=sum(q.get('early_step',0) for q in order),early_samples=sum(q.get('early_observation',0) for q in order),
       closed=sum(q['closed'] for q in order),unpermitted_steps=sum(q['extra_steps'] for q in order),
       strict_rejects=sum(bool(q['first']) and q['mode']=='enforce' for q in order),
       trace_events=sum(int(q['kernel_rows']) for q in kernel),trace_lost=sum(int(q['dropped']) for q in kernel),
       sleep_calls=sum(int(q['sleep']) for q in kernel),unmatched=sum(int(q['unmatched']) for q in kernel))
    (B/'results/verification.json').write_text(json.dumps(summary,indent=2))
    print(summary)
if __name__=='__main__':audit()
