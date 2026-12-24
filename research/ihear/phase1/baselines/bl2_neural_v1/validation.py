"""Test dispatch is irrevocably separate from the training entry point."""
from campaign import *
def freeze():
    f=P/'protocol/frozen.json'
    if f.exists():return read(f)
    protocol=lock_protocol()
    end=read(P/'protocol/decision.json')['limit']
    assert end in DEVPOINTS and end>=512 and end<=1024
    assert all(path(s,end).exists() for s in SEEDS)
    chosen={}
    rankings={}
    for seed in SEEDS:
        w=read(P/'logs'/f'best_{seed}_{end}.json')
        assert w==weights(seed,w['version'])
        panel_ranks=[(read(P/'logs'/f'dev_{seed}_{k}.json')['key'],k) for k in DEVPOINTS if k<=end]
        key,k=max(panel_ranks,key=lambda v:(v[0],-v[1]))
        assert k==w['version']
        chosen[str(seed)]=w
        rankings[str(seed)]=key
    primary=max(rankings,key=rankings.get)
    from h_campaign import spec,HS,POINTS
    h_rank,h_k=max([(read(P/'logs'/f'hdev_{k}.json')['key'],k) for k in POINTS],key=lambda z:(z[0],-z[1]))
    high=read(P/'logs/hbest_256.json')
    assert high==spec(h_k) and high['train_seed']==HS
    h_proto=read(P/'protocol/h_formal.json')
    for k,h in h_proto['files'].items():assert sha(k)==h
    jobs={}
    for arm in ARMS+['F'+s for s in chosen]+['H']:
        for h in SUBJECTS:
            for seed in TESTSEEDS:
                params=chosen[arm[1:]] if arm.startswith('F') else high if arm=='H' else {}
                jobs['test_'+arm+'_'+case_key(h,seed)]=job(h,seed,arm='F' if arm.startswith('F') else arm,split='test',dense=True,**params)
    ledger=[json.loads(x) for x in (P/'logs/ledger.jsonl').read_bytes().splitlines()]
    ledger+=[json.loads(x) for x in (P/'logs/h_ledger.jsonl').read_bytes().splitlines()]
    assert not any(x.get('split')=='test' for x in ledger)
    assert sum(x.get('split') in ['dev','baseline','recheck'] for x in ledger)+len(jobs)<=300
    files={**protocol['files'],**h_proto['files']}
    assert all((R/f'dc_{i}'/'metrics.json').exists() for i in range(9) if i!=4)
    existing=[read(R/n/'start.json')['case']['physical'] for n in [base(h,0) for h in TRAIN]+['dev_B_'+h for h in DEV]]
    assert len(set(js(v) for v in existing))==len(TRAIN)+len(DEV)
    # Avoid invoking the sealed test queue. Verify no parameter vector equals one used in development.
    for phys in existing:
        vector=[phys['height_m'],phys['body_mass_kg'],phys['passive_stiffness_nm_rad'][0],
            phys['passive_damping_nms_rad'][0],phys['thigh_length_scale'],phys['shank_length_scale'],
            phys['cuff_fraction_of_shank'],*phys['hip_translation_xz_m']]
        assert vector not in list(SUBJECTS.values())
    for k in [P/'protocol/formal.json',P/'protocol/decision.json',P/'validation.py',P/'analysis_n.py',P/'protocol/analysis.md',
              P/'protocol/authority.md',P/'protocol/authority.json',P/'authority_n.py',P/'plots_n.py',
              P/'protocol/mix.md',P/'mix_n.py',
              P/'protocol/h_formal.json',P/'h_analysis.py',P/'logs/hbest_256.json',P/'tables_n.py',
              Path(high['weights']),Path(high['weights']).parent/'state.pt',
              *(P/'logs'/f'hdev_{k}.json' for k in POINTS),
              *(P/'logs'/f'dev_{s}_{k}.json' for s in SEEDS for k in DEVPOINTS if k<=end),
              *(P/'logs'/f'best_{s}_{end}.json' for s in SEEDS),
              *[Path(w['weights']) for w in chosen.values()],*[(Path(w['weights']).parent/'state.pt') for w in chosen.values()]]:
        files[str(k)]=sha(k)
    seal=dict(epoch=time.time(),subjects=SUBJECTS,noise=TESTSEEDS,selection=chosen,ranks=rankings,primary=primary,high=high,h_rank=h_rank,
              files=files,jobs=jobs)
    create(f,seal)
    log(sealed=sha(f),primary=primary,selected=chosen,tests=len(jobs))
    return seal

def main():
    lock=(P/'logs/campaign.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    seal=freeze()
    for k,v in seal['files'].items():assert sha(k)==v,k
    jobs=seal['jobs']
    for arm in ARMS+['F'+str(s) for s in SEEDS]:
        subset={k:j for k,j in jobs.items() if k.startswith('test_'+arm+'_')}
        assert len(subset)==12
        batch(subset,3)
        log(complete_arm=arm,P0=sum(summary(n)['verified'] for n in subset))
    log(complete_f_and_control_tests=True)
    import h_campaign as hc
    high={n:j for n,j in jobs.items() if j['arm']=='H'}
    assert len(high)==12
    hc.dispatch(high)
    hc.notice(complete_h_test=True)
    log(complete_test=True)
if __name__=='__main__':main()
