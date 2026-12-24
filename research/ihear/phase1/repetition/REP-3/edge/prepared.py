from __future__ import annotations
from common import Box, enum, final6, guard6, hashlib, lab, now, np, pickle, replace, require, planner, rt, speed, upper

original_tool=rt._execute_interval.__globals__['tool_increment_certificate']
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
    # Only the process-local, non-solving section uses prepared A5 calls.
    require(guard6.same(guard),'WORKER_CONFIG')
    buf=[]
    speed.enable(4)
    try:
        for k in range(1 if rest else 10):
            j=lab.jet(speed.rational_states(s,k*20*.00025))
            c=replace(s.candidate,q_waypoint_rad=j[0],dq_waypoint_rad_s=j[1])
            m=mapper.prepare(c)
            t=m.execution_target.robot_cuff_target.world_from_cuff
            cert=original_tool(t,t,count=2)
            buf.append((j.tobytes(),pickle.dumps((m,cert),5)))
        return s.digest,mapper_id,tuple(buf)
    finally:speed.enable(0)
disp=planner.dispatch
def planned(b,z):
    t=disp(b,z)
    tick=now()
    t['map_bundle']=inside_plan(t['packet'].normal,'rest' in z)
    if 'rest' in z and z['rest'] is None and z['input']['task_phase'] is upper.RET:
        from repetition import static_outbound
        t['bottom']=static_outbound(t['packet'].normal)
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
