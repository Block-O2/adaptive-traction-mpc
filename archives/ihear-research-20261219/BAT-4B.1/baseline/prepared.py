"""One validated look-up row per point of this lease. No future observation, no resampling.
The same single worker prepares the purely reference-dependent loaded mapping.
"""
from taskgrid import *
import enum
from collections import Counter
import guard6
def seal(*roots):
    # Extend the existing A5 content check to the two plain allocator objects.
    # Dictionaries are not accepted. Live geometry is checked without copying
    # the diagnostic, state-dependent *last* certificate as execution evidence.
    rows=[];seen=set()
    def visit(v):
        if id(v) in seen:return
        seen.add(id(v))
        if type(v) in (int,float,bool,str,bytes,np.float64,type(None)):return
        if type(v)==tuple:
            for i in v:visit(i)
        elif type(v)==np.ndarray:
            assert v.dtype==np.dtype('float64') and v.flags.c_contiguous and not v.dtype.metadata
            rows.append((v,v.dtype,v.shape,v.flags.num,v.tobytes()))
        else:
            assert type(v) in (type(lab.alloc),type(lab.alloc.surface_model)) or final6.dataclasses.is_dataclass(v),type(v)
            attrs=vars(v)
            rows.append((v,type(v),tuple(item for pair in attrs.items() for item in pair)))
            for i in attrs.values():visit(i)
    for root in roots:visit(root)
    assert guard6.same(tuple(rows))
    return tuple(rows)
def config_id(c):
    return hashlib.sha256(pickle.dumps((c.spec,c.human_model,c.cuff_allocator),5)).digest()
def inside_plan(s,rest=False):
    g=mapper
    require(guard6.same(guard),'WORKER_CONFIG')
    # Sample using the original schedule at the same elapsed native clocks.
    buf=[]
    for k in range(1 if rest else 10):
        j=lab.jet(s.sample(k*20*.00025))
        c=replace(s.candidate,q_waypoint_rad=j[0],dq_waypoint_rad_s=j[1])
        value=g.prepare(c)
        buf.append((j.tobytes(),pickle.dumps(value,5)))
    return s.digest,mapper_id,tuple(buf)
disp=rest7.dispatch
def planned(b,z):
    t=disp(b,z)
    tick=now()
    t['map_bundle']=inside_plan(t['packet'].normal,'rest' in z)
    t['map_time']=now()-tick
    return t
def static():
    global mapper,guard,mapper_id
    mapper=rt.HumanWaypointMPCShadowContractV1(lab.spec,lab.mo,lab.alloc)
    guard=seal(mapper.spec,mapper.human_model,mapper.cuff_allocator)
    mapper_id=config_id(mapper)
    x=Box(q_rad=upper.start.copy(),dq_rad_s=np.zeros(2),ddq_rad_s2=np.zeros(2))
    s=upper.normal_schedule(upper.fork_values(x),(0,0),rt._candidate('BAT_stationary',upper.OUT,x.q_rad,x.dq_rad_s,lab.spec))
    return inside_plan(s,True)
def compatible(v,w):
    if type(v)!=type(w):return False
    if type(v)==np.ndarray:return v.shape==w.shape and v.dtype==w.dtype and v.tobytes()==w.tobytes()
    if isinstance(v,np.generic):return v.dtype==w.dtype and v.tobytes()==w.tobytes()
    if type(v) in (float,str,int,bool,type(None),bytes) or isinstance(v,enum.Enum):return v==w
    if type(v)==dict:return v.keys()==w.keys() and all(compatible(x,w[k]) for k,x in v.items())
    if type(v) in (tuple,list):return len(v)==len(w) and all(compatible(a,b) for a,b in zip(v,w))
    return compatible(vars(v),vars(w))
class Prepared(OnGrid):
    def __init__(self,loc,r):
        super().__init__(loc,r)
        h=self.d['contract']
        self.config=h
        require((r.entry_id if hasattr(r,'entry_keys') else config_id(h))==mapper_id,'MODEL_PREPARATION')
        self.original_prepare=h.prepare
        self.checkmap=r.test
        self.exact_maps=0;self.readmaps=0
        self.bounds=self.loc['clearance']
        self.cconfig=self.bounds.shank_contract,self.bounds.envelope,self.bounds.use_monotonic_certificate
        roots=(h.spec,h.human_model,h.cuff_allocator,self.belief,*self.cconfig,h.position_gain,h.velocity_gain)
        if hasattr(r,'sealed_roots'):
            previous,self.content=r.sealed_roots
            require(all(x is y for x,y in zip(previous,roots)) and guard6.same(self.content),'PRESEALED_CHANGED')
        else:self.content=seal(*roots)
        self.d['contract'].prepare=self.prepared_map
        self.map_bundle=r.entry_bundle
        self.scoped=None
    def eligibility(self,p):
        d=self.d;h=self.config;c=self.bounds
        require(d['model_sequence']==351 and not d.get('stage1g_owner_revoked') and
            not self.slot.revoked and d['contract'] is h and d['model'] is self.pointers[0] is h.human_model
            and d['allocator'] is self.pointers[2] is h.cuff_allocator and self.loc['spec'] is h.spec
            and self.loc['updater'].snapshot() is self.belief and self.loc['clearance'] is c
            and c.shank_contract is self.cconfig[0] and c.envelope is self.cconfig[1]
            and c.use_monotonic_certificate is self.cconfig[2] and guard6.same(self.content)
            and revised.version(p)==self.sealed and revised.environment()==revised.ENV,'VERSION')
    def prepared_map(self,c):
        s=self.plan.s;digest,sig,data=self.map_bundle
        require(digest==s.digest and sig==mapper_id and len(data)==(1 if self.plan.kind=='rest' else 10),'MAP_OWNER')
        k=self.f.k-self.plan.begin
        require(0<=k<10,'MAP_FORK')
        key,value=data[0 if len(data)==1 else k]
        require(key==self.ref.tobytes() and self.plan.valid(self.f.k),'MAP_REFERENCE')
        m=pickle.loads(value)
        require(compatible(c,m.candidate),'MAP_INPUT')
        self.readmaps+=1
        if self.checkmap:
            local=self.original_prepare(c)
            require(compatible(local,m),'MAP_CONTENT_DIFFERENT')
            self.exact_maps+=1
        return replace(m,candidate=c)
    def activate(self,j,p,phase,f):
        q=super().activate(j,p,phase,f)
        a=j.ans
        self.map_bundle=a['map_bundle']
        self.provenance[-1].update(worker_prepare=a['map_time'],ipc=a['size'])
        return q
    def save(self):
        super().save()
        store('mapped.json',dict(read=self.readmaps,pair=self.exact_maps,guards=len(self.content),
               signature=mapper_id.hex(),kind='reference_only_static' ))
def prepared_trial(cls=Prepared,custom=None):
    initial=static()
    def configure(r):
        setup_grid(r);r.entry_bundle=initial
        if custom:custom(r)
    with patch.object(rest7,'dispatch',planned):
        trial(int(sys.argv[1]),int(sys.argv[2]),cls=cls,setup=configure)
if __name__=='__main__':prepared_trial()
