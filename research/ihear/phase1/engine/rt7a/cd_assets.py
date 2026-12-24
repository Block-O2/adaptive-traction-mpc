"""Process-private double buffer. Keep the loaded solver, static quadrature,
robot bytes and allocator. Only model-dependent values have a new lifetime."""
import sys,copy,types,pickle
from common import lab,rt,np,Box,require,replace,final6,revised,upper,planner,guard6,speed,now,cpu,worker
import prepared as pr
from continuous import margin,snapshot
def belief(previous,msg):
    i,v=msg[:2]
    H,b=msg[2:6],msg[6:]
    require(len(msg)==17 and np.isfinite(msg).all() and v==previous.sequence+1 and
            int(i)==i and margin(b)>=.03 and np.all(b[3:7]>0) and np.all(b[9:]>0),'OFFER')
    g=previous.geometry
    pt=H[:2]-g.origin_world_m[[0,2]]
    geo=replace(g,hip_plane_m=pt,thigh_length_m=float(H[2]),knee_to_cuff_in_cuff_m=np.array([H[3],0.]))
    q=replace(previous,geometry=geo,sequence=int(v),beta=b.copy(),dynamics_sample_count=int(i)+1,
              accepted_beta_update_count=previous.accepted_beta_update_count+1)
    require(not q.deployable_truth_consumed and not np.any(q.state_residual_weights_nm) and
            q.dynamics_sample_count>previous.dynamics_sample_count and q.geometry_source=='ONLINE_ESTIMATED','SNAPSHOT')
    return pickle.loads(pickle.dumps(q,5))

def make(b):
    # No import/recompilation of BAT modules and no writes to live namespaces.
    t=now();c=cpu()
    mo=b.human_model()
    cl=rt.CombinedRigidTableClearanceV1(rt.SessionClearanceContract(mo.geometry,geometry_source=lab.cl.shank_contract.geometry_source),
       rt.RigidTableReferenceEnvelopeV1(mo.geometry),use_monotonic_certificate=lab.cl.use_monotonic_certificate)
    sch=copy.copy(lab.sch)
    object.__setattr__(sch,'human_model',mo)
    object.__setattr__(sch,'human_geometry',mo.geometry)
    object.__setattr__(sch,'clearance_evaluator',cl)
    key=lab.model_key(b,cl)
    env=cl.envelope
    ph=lab.world.arc.phases
    floor={k:max(0.,float(np.min(cl.evaluate(np.vstack([lab.world.HOME,p.goal]))))) for k,p in ph.items()}
    reach=lab.world.reach.copy()
    reach[2:]+=mo.geometry.cuff_distance_m-lab.mo.geometry.cuff_distance_m
    V,A=lab.world.V,lab.world.A
    bound=mo.geometry.thigh_length_m*(A[0]+V[0]**2)+reach*(sum(A)+sum(V)**2)
    bound[0]=0.
    full=lab.world.Kernel(mo)
    mapper=rt.HumanWaypointMPCShadowContractV1(lab.spec,mo,lab.alloc)
    arc=copy.copy(lab.world.arc);arc.b=b;arc.sch=sch
    w=dict(arc=arc,MODEL=mo,FULL=full,g=b.geometry,ENV=env,reach=reach,K=bound,FLOOR=floor)
    x=dict(belief=b,mo=mo,cl=cl,sch=sch,contract=mapper,key=key)
    bundle=Box(x=x,w=w,key=key,mapper=mapper,sig=pr.config_id(mapper),guard=pr.seal(lab.spec,mo,lab.alloc),
        graph=final6.snapshot_key(b,cl),cconfig=(cl.shank_contract,env,cl.use_monotonic_certificate))
    require(np.array_equal(full.b,b.beta) and not np.any(full.W) and env.geometry is b.geometry,'FULL')
    bundle.cpu=cpu()-c;bundle.ns=now()-t
    return bundle

def prepare(t,b):
    from task_cpp_adapter import refresh
    n=now();c=cpu()
    a=make(b)
    h=t.config
    a.content=pr.seal(h.spec,a.x['mo'],h.cuff_allocator,b,*a.cconfig,h.position_gain,h.velocity_gain)
    a.ctx=refresh(a.x['mo'],a.x['cl'],a.key)
    a.ns=now()-n;a.cpu=cpu()-c
    return a

def globals_for_world():
    # BAT-0 imports constants by value in score, path and search. No rebuild
    # of Gauss nodes or solver. Replace every captured variable together.
    w,L=lab.world,lab.L
    return (vars(w),vars(L),L.continuous.__globals__,L.Batch.__init__.__globals__)

def install(a,bat=None):
    old={k:getattr(lab,k) for k in a.x}
    for name in 'lab upper handoff policy revised service6 final6 study speed tier3 tier4 planner samples'.split():
        mod=sys.modules.get(name)
        if mod is not None:
            for k,v in a.x.items():
                if getattr(mod,k,None) is old[k]:setattr(mod,k,v)
    for d in globals_for_world():
        d.update({k:v for k,v in a.w.items() if k in d})
    pr.mapper,pr.mapper_id,pr.guard=a.mapper,a.sig,a.guard
    final6.graph=a.graph
    revised.ENV=revised.environment()
    lab.pred.bind_model()
    if bat is not None:bat.sch,bat.b=lab.sch,lab.belief
    require(lab.key==revised.ENV[0]==a.key==planner.key and
        lab.pred.model is upper.mo is lab.mo and guard6.same(a.graph) and guard6.same(a.guard)
        and final6.belief is planner.belief is lab.belief is lab.world.arc.b and
        lab.world.FULL is lab.L.continuous.__globals__['FULL'] and lab.world.ENV is lab.cl.envelope
        and lab.sch.clearance_evaluator is lab.cl and lab.sch.human_model is lab.mo,'GENERATION')

def current():
    return Box(key=lab.key,x={k:getattr(lab,k) for k in ('belief','mo','cl','sch','contract','key')},
        w={k:getattr(lab.world,k) for k in ('arc','MODEL','FULL','g','ENV','reach','K','FLOOR')},
        mapper=pr.mapper,sig=pr.mapper_id,guard=pr.guard,graph=final6.graph)
