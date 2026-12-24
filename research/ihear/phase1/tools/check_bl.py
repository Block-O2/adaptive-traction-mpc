"""Offline interface probes. No optimizer updates and no physical simulation."""
from pathlib import Path
import sys,os,json,hashlib,subprocess
import numpy as np
base=Path(os.environ['IHEAR_ROOT'])/'baselines'
sys.path.insert(0,str(base/'bl2_neural_v1'))
import study,episode_n,h_episode,ppo,validation,h_campaign,analysis_n
from infer_n import Policy
from h_policy import EventPolicy
from episode import Live
subprocess.run(['sha256sum','--quiet','-c','protocol/frozen.sha256'],check=True,cwd=study.T)
freeze=validation.freeze()
for name,digest in freeze['files'].items():
    assert Path(name).resolve().is_relative_to(base) and study.sha(name)==digest,name
report=dict(frozen_files=len(freeze['files']),jobs=len(freeze['jobs']),callbacks={},actors={})
params=study.read(base/'params.json')
obs=dict(phase='RETURN',estimated_q_dq=[2.05,2.02,0.,0.],force=[40.,1.,0.],moment=[1.,0.,0.],
         source=.1,measured_at=.095,greedy='B',candidates=[dict(label='B',delta=[-.3,-.3])])
for arm,param in params.items():
    # Load unchanged test descriptors and instantiate the original Live adapter.
    j=next(k for k in freeze['jobs'].values() if k['arm']==arm and k['noise']==170611)
    cfg,live=episode_n.setup(j)
    assert cfg['execution_mode']=='SCIENTIFIC_SIMULATION' and live.controller==param
    live.events=[{}]
    live.site='R1'
    act=live.route('B',obs)
    assert act['kind']=='expanded' and np.isfinite(act['alpha']+act['scale']).all()
    if arm=='R17v':
        assert act['alpha']==param['fixed']['R1']['alpha'] and act['scale']==param['fixed']['R1']['scale']
    report['callbacks'][arm]=act
for spec in [*freeze['selection'].values(),freeze['high']]:
    name=Path(spec['weights'])
    assert study.sha(name)==spec['hash']
    seed=spec['train_seed']
    event=seed==146903
    pi=(EventPolicy if event else Policy)(name,seed)
    for x in (pi.center,pi.scale,pi.std):assert np.isfinite(x).all()
    act=(pi.draw if event else pi.sample)(pi.center.copy(),False)[2]
    assert np.isfinite(act).all() and act.shape==((4,) if event else (2,))
    report['actors'][name.parent.name]=dict(sha256=spec['hash'],input_size=len(pi.center),action=act.tolist())
assert len(report['actors'])==4
np.testing.assert_equal(ppo.gae([1.,2.],[0.,0.],[0,1]),[1.+2.*ppo.LAM,2.])
report['GAE']='ok'
report['torch']=ppo.torch.__version__
report['scope']='Synthetic callback, deterministic center forward pass, sealed setup and GAE only'
(Path('results')/'bl_check.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report))
