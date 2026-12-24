"""Supplementary, predeclared sustained excitation. No learned weights or training edits."""
from study import *
from itertools import product
from fusion_checks import assert_chain
import fcntl
def build():
    z=P/'protocol/initial.npz'
    with np.load(z) as archive:w=dict(archive)
    assert not w['w3'].any() and not w['b3'].any()
    jobs={}
    for i,(x,y) in enumerate(product([-1,0,1],repeat=2)):
        if not (x or y):continue
        n='dc_'+str(i)
        params={**w,'b3':np.arctanh(.98*np.array([x,y])).astype('f')}
        file=P/'protocol'/(n+'.npz')
        if not file.exists():
            with file.open('xb') as f:np.savez_compressed(f,**params)
        with np.load(file) as f:
            assert all(np.array_equal(v,f[k]) for k,v in params.items())
        jobs[n]=job(arm='sustained',weights=str(file),hash=sha(file),fraction=.25,dc=[.98*x,.98*y])
    return jobs
def check_probe(n,j):
    s=summary(n)
    if not s['verified']:return
    with np.load(R/n/'fast.npz') as f,np.load(R/n/'action.npz') as a,np.load(R/n/'native/trace.npz') as t:
        ix=np.flatnonzero(t['stage']=='TASK')[:-1]
        assert_chain(dict(f),t['cr12_actuator_command_nm'][ix])
        assert np.allclose(a['sampled_action'],j['dc'],atol=1e-7,rtol=0)
        assert np.any(f['actual']!=f['b6'])
def run():
    lock=(P/'logs/campaign.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    check()
    assert not (P/'protocol/frozen.json').exists()
    assert all((P/'logs'/f'best_{s}_512.json').exists() for s in SEEDS)
    assert all((R/f'dev_{a}_{h}'/'metrics.json').exists() for a in ARMS for h in DEV)
    proto=read(P/'protocol/formal.json')
    for k,h in proto['files'].items():assert sha(k)==h
    assert proto['amplitude']==.25
    jobs=build()
    previously=[json.loads(l) for l in (P/'logs/ledger.jsonl').read_bytes().splitlines()]
    assert sum(z.get('split')=='qual' for z in previously)+sum(not (R/n/'metrics.json').exists() for n in jobs)<=24
    config=dict(jobs=jobs,source=sha(__file__),note=sha(P/'protocol/authority.md'),formal=sha(P/'protocol/formal.json'))
    once(P/'protocol/authority.json',config)
    log(physical_supplement=sha(P/'protocol/authority.json'))
    batch(jobs,3)
    for n,j in jobs.items():check_probe(n,j)
    log(physical_supplement_complete={n:summary(n)['verified'] for n in jobs})
if __name__=='__main__':run()
