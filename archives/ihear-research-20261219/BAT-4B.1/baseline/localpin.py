"""Experiment thread affinity only. Defaults exactly to T2."""
from pathlib import Path
import os,sys,json,time
def sample():
    return {int(k[3:]):list(map(int,t[:8])) for line in Path('/proc/stat').read_text().splitlines()
            for k,*t in [line.split()] if k.startswith('cpu') and k!='cpu'}
def loads(a,b):
    return {i:1-(v[3]+v[4]-a[i][3]-a[i][4])/max(1,sum(v)-sum(a[i])) for i,v in b.items()}
if __name__=='__main__':
    a=sample();time.sleep(.8);load=loads(a,sample())
    pair=list(map(int,json.loads(Path('results/audit.json').read_text())['pair'].split(',')))
    if sys.argv[-1].startswith('cpu='):
        gx=list(map(int,sys.argv.pop().split('=')[1].split(',')))
        assert len(set(gx))==len(gx)==3 and 2 not in gx
        pair=gx[:2];os.environ['PHYS_CPU']=str(gx[2])
    assert 2 not in pair
    allowed=os.sched_getaffinity(0)
    assert set(pair+[int(os.environ['PHYS_CPU'])])<=allowed
    os.environ['CPU_PAIR']=','.join(map(str,pair))
    with open('logs/loads.jsonl','a') as f:print(json.dumps(dict(job=sys.argv[1:],load=load,pair=pair,t=time.time(),physics=os.environ['PHYS_CPU'])),file=f)
    print(sys.argv[1:],pair,[load[i] for i in pair])
    if sys.argv[1]!='cores.py':os.sched_setaffinity(0,pair)
    os.execv(sys.executable,[sys.executable,'-B','-u',*sys.argv[1:]])
