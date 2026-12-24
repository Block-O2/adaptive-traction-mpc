"""Read closed archives a physical block, a control block or one repetition at a time."""
from pathlib import Path
import json,hashlib,csv,sys,gzip,pickle,os
import numpy as np
def digest(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        while block:=f.read(1048576):h.update(block)
    return h.hexdigest()
if not __debug__:raise RuntimeError('Run with assertions enabled')
S=40960
P=S//20
DT=.00025
FROZEN=Path('../iHEAR-REP-1')
def jsonval(x):
    if isinstance(x,np.ndarray):return x.tolist()
    if isinstance(x,np.generic):return x.item()
    if isinstance(x,Path):return x.as_posix()
    if isinstance(x,set):return sorted(x)
    raise TypeError(type(x))
def read(p):return json.loads(Path(p).read_bytes())
def write(p,a):Path(p).write_text(json.dumps(a,allow_nan=False,default=jsonval,indent=1,ensure_ascii=False),encoding='utf8')
def rows(p):
    with Path(p).open(encoding='utf-8-sig',newline='') as h:return list(csv.DictReader(h))
def save(name,items):
    items=list(items)
    if not items:return
    with open('tables/'+name+'.csv','w',encoding='utf-8-sig',newline='') as h:
        w=csv.DictWriter(h,fieldnames=list(dict.fromkeys(k for v in items for k in v)))
        w.writeheader();w.writerows(items)
def norm(x):return np.linalg.norm(x,axis=-1)
def rms(x):return np.sqrt(np.mean(np.square(x),axis=0))
def sha(x):return hashlib.sha256(x.tobytes()).hexdigest()
def part(x,keys):return tuple(x.get(k) for k in keys.split())
def simple(x):return json.loads(json.dumps(x,default=jsonval))
def equal(a,b,msg):
    assert a.shape==b.shape and a.dtype==b.dtype,(msg,a.shape,b.shape)
    if a.tobytes()!=b.tobytes():
        idx=(np.flatnonzero(a.reshape(-1).view('u1')!=b.reshape(-1).view('u1'))[0]//a.itemsize)
        raise AssertionError((msg,np.unravel_index(idx,a.shape),a.flat[idx],b.flat[idx]))
def project(r,keys):return {k:r.get(k) for k in keys.split()}
def stream_lines(p):
    with gzip.open(p,'rt',encoding='utf8') as f:
        for l in f:yield json.loads(l)
def motion(tag):
    p=Path('runs')/tag
    change=read(p/'D_EVENTS.json')
    res=[]
    for r in read(p/'repetitions.json'):
        a,b=r['start'],r['k']
        changes=[v for v in change if a<v['k']<b]
        assert [v['new'] for v in changes]==['HOLD','RETURN']
        h,t=[v['k'] for v in changes]
        res.append((a,h,t,b))
    return res
def plan_list(p):
    q=rows(p/'plans.csv')
    for z in read(p/'bottom.json'):
        q.append(dict(k=str(z['k']),source=str(z['source']),idx=str(z['idx']),digest=z['digest'],
                      kind='rest',phase=z['phase'],origin=str(z['origin']),static_bottom=True))
    return sorted(q,key=lambda v:int(v['k']))
class Data:
    def __init__(self,tag):
        self.tag=tag;self.p=p=Path('runs')/tag
        self.raw=Path('raw')/tag
        self.blocks=read(p/'segments/index.json')
        self.parts=motion(tag)
        self.done=self.get('repetitions')
        self.cfg=self.get('rep_config')
        self.plans=plan_list(p)
        self.anchors=self.get('boundary_values')
        self.runtime=p/'native/chunks'
        self.catalog=read(self.runtime/'index.json')
    def get(self,name):return read(self.p/(name+'.json'))
    def anchors_for(self,n):
        result={v['event']:v for v in self.anchors if v['rep']==n}
        assert list(result)==['A','M','T']
        return result
    def lists(self,key,lo=0,hi=None,verify=False):
        pos=0
        for row in self.catalog:
            if row['key']!=key:continue
            i=row['first'];j=i+row['n']
            assert i==pos,(key,i,pos)
            pos=j
            if j<=lo:continue
            if hi!=None and i>=hi:break
            p=self.runtime/row['file']
            if verify:assert digest(p)==row['sha256']
            z=read(p);assert len(z)==row['n']
            yield from z[max(0,lo-i):None if hi==None else hi-i]
    def interval(self,a,b,raw=False):
        # Include physical endpoints. Frame k is indexed by its source sample.
        arr=np.empty((20*(b-a)+1,37))
        if a==0:arr[0]=np.load(self.p/'origin_node.npy')
        n=int(a==0)
        trace=[];events=[];hist=[]
        for v in self.blocks:
            if v['first']+v['n']<20*a or v['k']>b:continue
            with open(self.p/'segments'/v['file'],'rb') as f:d=pickle.load(f)
            start=d['k']*20+1;stop=start+len(d['x'])
            i=max(a*20,start);j=min(b*20+1,stop)
            if j>i:
                assert i-a*20==n
                arr[n:n+j-i]=d['x'][i-start:j-start,:37];n+=j-i
            left=max(a-d['k'],0);right=b-d['k']+1
            trace.extend(d['trace'][left:right]);events.extend(d['event'][left:right])
            if raw:hist.extend(d['history_window'][left:right])
        assert n==len(arr) and len(trace)==len(events)==b-a+1
        q=np.array([np.r_[v['reference_q_rad'],v['reference_dq_rad_s'],v['reference_ddq_rad_s2']] for v in trace])
        return arr,q,trace,events,hist
