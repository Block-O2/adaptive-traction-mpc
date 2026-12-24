"""The normal response is always qualified on the original request. A second
certificate, if present, only covers the exact same polynomial/lease interval.
Only a subsequent authenticated request can select the standby generation."""
from common import lab,np,require,now,cpu,Box,replace,planner,os
from cd_assets import make,install,current
import prepared as pr

def solve(bat,z,normal):
    t=z['token']
    if t['key']!=lab.key:
        a=getattr(bat,'standby',None)
        require(a and a.key==t['key'] and a.key[0]==lab.key[0]+1,'WORKER_UNKNOWN_VERSION')
        install(a,bat)
        bat.standby=None
    require(t['key']==lab.model_key(bat.b,bat.sch.clearance_evaluator) and bat.b is lab.belief and
            np.array_equal(bat.w.FULL.b,bat.b.beta) and not np.any(bat.w.FULL.W),'WORKER_MODEL')
    if os.environ.get('CD_FAULT')=='late_plan' and t['request']==3:
        import time
        time.sleep(.068)
    ans=normal(bat,z)
    require(ans['packet'].key==lab.key and ans['map_bundle'][1]==pr.mapper_id,'WORKER_MAP')
    proof=dict(key=lab.key[1],mapper=pr.mapper_id.hex(),seq=lab.key[0],worker=os.getpid())
    if 'rest' not in z:
        e=bat.pools[-1]
        require(e.chosen and e.chosen.s is ans['packet'].normal and e.chosen.group.reason[e.chosen.j]=='passed','WORKER_SOLVE')
        proof.update(cost=float(e.chosen.J),selected=ans['row']['selected'],nodes=int(e.counts['dyn_nodes']),
                     residual=e.res.tolist())
    ans['model_use']=proof
    return ans

def certify(bat,z,s,source):
    t=z['token']
    ans={}
    start=now();c=cpu()
    keep=current()
    try:
        b,expected,obs=z['trial']
        require('rest' not in z and b.sequence==bat.b.sequence+1 and not b.deployable_truth_consumed and
                not np.any(b.state_residual_weights_nm) and np.isfinite(obs).all(),'TRIAL')
        a=getattr(bat,'standby',None)
        if a is None or a.key!=expected:a=make(b)
        require(a.key==expected,'WORKER_CONTENT')
        bat.standby=a
        install(a,bat)
        # Revalidate the candidate at the same measured source as the request.
        require(s.digest==planner.channel.identity(s),'CERT_IDENTITY')
        w=lab.world
        x=replace(source,obs=obs,held=None,elapsed=0.,proof=None,override=None)
        require(w.agrees(s,x),'SCREEN_JOIN')
        proof2=w.motion_proof(s)
        search=lab.L.Search(x,'B',True)
        pick=search.old(s,'inc')
        require(pick is not None and pick.s is s and pick.row()['status']=='passed','MODEL_SCREEN')
        out=pr.inside_plan(s)
        require(out[0]==s.digest==planner.channel.identity(s) and out[1]==a.sig,'SCREEN_MAP')
        ans['trial']=dict(key=a.key,prior=keep.key,source=t['source'],request=t['request'],fork=t['fork'],
           digest=s.digest,maps=out,proof=proof2,cost=float(pick.J),worker_ns=now()-start,worker_cpu=cpu()-c)
    except Exception as err:
        ans['decline']=repr(err)
    finally:install(keep,bat)
    return ans
