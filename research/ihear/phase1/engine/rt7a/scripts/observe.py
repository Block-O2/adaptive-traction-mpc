"""Same 5 Hz outside observer on both sides. The controller inherits the usual CPU set."""
import os,time,sys,subprocess,resource,csv,json
from pathlib import Path
out=Path(os.environ['CL_RUN'])
def dump(name,rows):
    if rows:
        with (out/name).open('x',newline='') as f:
            w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
def threads(pid,role):
    tasks=Path('/proc',str(pid),'task')
    for t in tasks.iterdir():
        try:
            n=time.monotonic_ns()
            s=(t/'stat').read_text().rsplit(')',1)[1].split()
            m=dict(v.split(':',1) for v in (t/'status').read_text().splitlines() if ':' in v)
            z=(t/'schedstat').read_text().split()
            thread.append(dict(mono=n,read_end=time.monotonic_ns(),role=role if str(pid)==t.name else 'tid',pid=pid,tid=t.name,
               affinity=m['Cpus_allowed_list'].strip(),core=s[36],state=s[0],cpu_ns=z[0],rq_ns=z[1],slots=z[2],vol=m['voluntary_ctxt_switches'].strip(),
               invol=m['nonvoluntary_ctxt_switches'].strip(),minflt=s[7],majflt=s[9],uticks=s[11],sticks=s[12]))
        except (OSError,KeyError,IndexError):continue
def capture(pid):
    n=time.monotonic_ns();d={'mono':n,'load':Path('/proc/loadavg').read_text().split()[0]}
    for l in Path('/proc/stat').read_text().splitlines():
        k,*v=l.split()
        if k in ('cpu','cpu15','cpu23','cpu10'):
            v=list(map(int,v[:8]));d[k+'_sum']=sum(v);d[k+'_idle']=v[3]+v[4]
    host.append(d)
    try:
        threads(pid,'main')
        for v in Path('/proc',str(pid),'task',str(pid),'children').read_text().split():
            try:threads(v,'child')
            except OSError:pass
    except OSError:pass
host=[];thread=[]
start=time.monotonic_ns()
proc=subprocess.Popen(sys.argv[1:])
if 6 in os.sched_getaffinity(0):os.sched_setaffinity(0,{6})
while proc.poll() is None:
    capture(proc.pid)
    time.sleep(.20)
end=time.monotonic_ns()
dump('threads.csv',thread);dump('background.csv',host)
r=resource.getrusage(resource.RUSAGE_CHILDREN)
(out/'observer.json').write_text(json.dumps(dict(pid=proc.pid,observer=os.getpid(),start=start,end=end,returncode=proc.returncode,
    observer_affinity=sorted(os.sched_getaffinity(0)),child_usage={k:getattr(r,k) for k in dir(r) if k.startswith('ru_')}),indent=1))
sys.exit(proc.returncode)
