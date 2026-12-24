"""No simulation in this test. Check fresh episodes and retained protection fixtures."""
from train import *
import policy
def checks():
    b=audit('D0main',A)
    for n in ['off','zero','fault']:
        r=audit(n)
        assert r['verified'] and all(r['checks'].values()) and all(r['extra_checks'].values())
        assert all(e['obs']['measured_at']<=e['source'] and e['obs']['phase']== 'RETURN' or
                   (e['gate']=='B' and 'raw' not in e) for e in events(n))
        if n!='fault':assert r['hashes']==b['hashes']
    assert len(b['hashes'])==8
    f=[e for e in events('fault') if e['site'].startswith('R')]
    assert [e['gate'] for e in f]==['certified']*2+['fallback_B']*3+['B']
    assert all(e['actual']['n']>0 for e in f)
    assert [e['obs'] for e in events('zero')]==[e['obs'] for e in events('off')]
    assert f[1]['obs']!=events('zero')[f[1]['i']]['obs']
    assert all(np.any(np.array(e['expansion']['v'])!=e['expansion']['v_native']) for e in f[:2])
    m.d.R=P/'runs'
    m.d.S=P/'scores'
    evidence=m.d.prefix('off','fault',f[0]['i'])
    assert all(v is not None for v in evidence.values())
    print('E0 E1',b['hashes'],evidence)
    for tag in ['factor_e12_edge1','factor_e12_edge3','repeat_e12_match1','repeat_e12_match3']:
        failure=audit(tag,A)
        assert failure['status']=='ABORTED' and not failure['verified']
        assert summary([dict(P0=False)])==dict(P0=False,key=[2])
        print(tag,failure['reason'],read(A/'runs'/tag/'proof.json')['certified'])
    print('raw exception',read(P/'runs/fault/result.json')['status'],[e.get('reason') for e in f])
    print('fault sample',outcome('fault',b['phases']))
    for e in f:
        assert policy.infer(e['obs'],INIT[4],None)[0]==policy.infer(e['obs'],INIT[4],[0.]*4)[0]
    print('PASS')
if __name__=='__main__':checks()
