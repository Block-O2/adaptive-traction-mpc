"""Bind original model-dependent objects only from the current fitted snapshot."""
import sys
import numpy as np
from liveid import digest,clock
import lab,upper,final6,revised,prepared as pr
import guard6,worker,preparation

def bind_live(b,bat=None):
    assert lab.belief.sequence==0 and b.sequence==1 and b.dynamics_sample_count==0
    assert b.dynamics_source in ('ONLINE_ESTIMATED','FIXED_NOMINAL') and not b.deployable_truth_consumed
    assert not b.residual_update_count and not np.any(b.state_residual_weights_nm) and not b.accepted_beta_update_count
    x=lab.build(b)
    x['key']=lab.model_key(b,x['cl'])
    assert x['key'][0]==b.sequence
    # Reinstall only actual imported aliases of lab's model fields. Never mutate
    # the physical model, sensor data, or current runtime from the adapter.
    names='lab upper handoff policy revised service6 final6 study speed tier3 tier4 planner samples'
    old={k:getattr(lab,k) for k in x}
    for name in names.split():
        mod=sys.modules.get(name)
        if mod is None:continue
        for key,obj in x.items():
            if getattr(mod,key,None) is old[key]:setattr(mod,key,obj)
    lab.pred.bind_model()
    final6.graph=final6.snapshot_key(b,lab.cl)
    revised.ENV=revised.environment()
    assert guard6.same(final6.graph) and final6.belief is upper.belief is b and lab.pred.model is lab.mo
    assert revised.ENV[0]==lab.key==lab.model_key(b,lab.cl)
    if bat is not None:
        assert not bat.rows
        bat.w,bat.lib,bat.sch,bat.b=lab.world,lab.L,lab.sch,b
        upper.instrument(bat)

def target(q):
    assert q.shape==(2,) and np.isfinite(q).all()
    upper.start=q.copy()
    upper.outph=lab.Phase(upper.start,upper.go)

def bind_entry(front,q,plant):
    log=front.identifier
    assert lab.belief is log.at_fit and not hasattr(front.resources,'task_assets')
    target(q)
    r=front.resources
    r.entry_bundle=pr.static()
    worker.apply_arm(5)
    r.initial=preparation.entry_split()
    preparation.identity_setup(r)
    r.task_assets=r.asset_class(plant)
    log.r.update(bind_end=clock(),key=lab.key,terminal=q,entry_sha=digest(lab.belief.value_state_record()))
