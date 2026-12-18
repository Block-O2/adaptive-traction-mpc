"""Independent numerical equivalence. Never use instrumented times as performance data."""
from service6 import *
from enum import Enum
from dataclasses import is_dataclass,fields as datafields
import struct,collections
def flatten(x,out):
    if isinstance(x,np.ndarray):
        out.append((x.dtype.str,x.shape,x.tobytes()))
    elif isinstance(x,(float,np.floating)):
        out.append(struct.pack('d',x))
    elif type(x) is object:out.append('private-nonce')
    elif isinstance(x,Enum):out.append((type(x).__name__,x.value))
    elif is_dataclass(x):
        out.append(type(x).__name__)
        for f in datafields(x):
            if f.name not in ('computation_ms',):flatten(getattr(x,f.name),out)
    elif isinstance(x,dict):
        for k,v in x.items():
            if k not in ('construction_finish_ns','computation_ms'):out.append(k);flatten(v,out)
    elif isinstance(x,(list,tuple,collections.deque)):
        out.append(len(x))
        for z in x:flatten(z,out)
    elif x is None or isinstance(x,(str,int,np.integer,np.bool_)):out.append(x)
    else:raise ValueError(type(x))
def sequence(x):
    v=[];flatten(x,v);return v
def sha(v):
    paper=pickle.Pickler
    import io
    buf=io.BytesIO()
    pick=paper(buf,protocol=5);pick.fast=True;pick.dump(v)
    return hashlib.sha256(buf.getbuffer()).hexdigest()
class Deep:
    def setup(self):
        self.results=[];self.ref={};self.count=Counter()
        def watch(obj,name):
            old=getattr(obj,name)
            def logged(*a,**kw):
                x=old(*a,**kw)
                self.calls.setdefault(name,[]).append(x)
                return x
            setattr(obj,name,logged)
        for cls,fn in ((hw.HumanWaypointMPCShadowContractV1,'command'),
           (ca.CuffAwareSagittalAllocator,'allocate'),(ca.CuffAwareSagittalAllocator,'allocate_wrenches_batch'),
           (sf.Stage4ExecutableForceFilter,'__call__'),(le.Stage5LoadedExecutionContext,'preview_command_batch'),
           (backup.code.RobotStop,'command')):
            watch(cls,fn)
        orig=lab.compute
        def calc(args,**kw):
            out=orig(args,**kw)
            self.calls['projections']=args['last_execution_attempt']
            self.calls['decision']=out
            return out
        lab.compute=calc
        bat6.counts(True)
    def before(self,k,arm,g):
        self.calls={}
    def after(self,k,arm,g,e):
        assert len(self.calls['allocate'])==len(self.calls['__call__'])==len(self.calls['preview_command_batch'])==1
        assert len(self.calls['command'])==2 and len(self.calls['allocate_wrenches_batch'])==2
        r=g.fb.h.reference_motion_history
        groups=dict(estimate=(e.f.obs,e.f.it,g.obs._last),split=(e.split,e.verdict,g.mon._history),
            reference=e.ref,allocation=(self.calls['allocate'],self.calls['allocate_wrenches_batch']),
            filter=(self.calls['__call__'],self.calls['preview_command_batch']),control=self.calls['command'][1],
            geometry=(self.calls['projections'],self.calls['decision']),feedback=e.cmd,backup=(self.calls['command'][0],e.stop),
            segments=(e.y,e.w),history=(g.fb.pre,g.fb.pre_s,g.fb.pre_t,g.fb.history.rows[-1],len(g.fb.history.rows),
              g.fb.history.rows[0]['receipt_index'],r.samples,r.attempt_commit_count,r.valid_since),
            authority=(e.s,e.phase,e.shared,e.valid,e.ctx,e.dyn,e.real_check,e.q.lease,e.mode,g.g.last,g.g.state,g.t.st,g.t.rows[-1]))
        rec=dict(k=k,arm=arm)
        for label,v in groups.items():
            x=sequence(v)
            if arm==0:self.ref[label]=x;self.count[label]+=len(x)
            if self.ref[label]!=x:
                ref=self.ref[label]
                for i,(a,b) in enumerate(zip(ref,x)):
                    if a!=b:
                        print('DIFF',k,label,i,str(a)[:200],str(b)[:200])
                        break
                raise AssertionError((label,k,len(ref),len(x)))
            rec[label]=sha(x)
        self.results.append(rec)
    def finish(self,path):
        counts=bat6.counts(False)
        save(path/'deep.json',dict(leaves=self.count,native=counts,timing_excluded=['computation_ms','construction_finish_ns']))
        put(path/'deep.csv',self.results)
if __name__=='__main__':
    run(sys.argv[1],list(map(int,sys.argv[2])),int(sys.argv[3]),hook=Deep())
