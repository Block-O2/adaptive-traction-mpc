"""Verify the evidence before loading pickles. Paths are relative to this study."""
from records import *
import platform,sys
tags=['A01','B01','C01','R03','R05','R30']
def record():
    import matplotlib
    base=read(FROZEN/'config.json');build=read('results/build.json')
    assert build['binary']==base['rep_binary']
    assert read(FROZEN/'checks/A03/verdict.json')['sha']==read('checks/A01_continuity.json')['physics37_sha256']
    f=Path('evidence/frozen_after.txt')
    assert f.read_bytes()==Path('evidence/frozen.txt').read_bytes()
    assert 'PASS 1234' in Path('evidence/rep1_verify.txt').read_text(encoding='utf-8-sig')
    known=read(FROZEN/'evidence/environment.json')
    env={**project(known,'wsl runtime external_revisions affinity cpu'), 'compile':build,
          'host_precheck':'evidence/host.txt','host_per_run':'logs/*.host','observer':'runs/*/observer.json',
          'analysis':dict(platform=platform.platform(),python=sys.version,python_path=sys.executable,numpy=np.__version__,matplotlib=matplotlib.__version__)}
    write('evidence/environment.json',env)
    archive={};test=[];procs=[];versions={};totals=[]
    B=Data('R30');params=B.get('identifier_off')
    for tag in tags:
        d=Data(tag)
        config=d.cfg
        assert params==d.get('identifier_off')
        for filename in ['task_core.cpp','task_cpp_adapter.py']:
            assert digest('src/'+filename)==digest(FROZEN/'src'/filename)
        assert (d.p/'abi.sha256').read_bytes()==(FROZEN/'runs/B03/abi.sha256').read_bytes()
        diff=[]
        for line in (d.p/'source.sha256').read_text().splitlines():
            sig,fn=line.split('  ',1)
            short=Path(fn).name
            assert digest(d.p/'code'/short)==sig
            if digest(Path('edge')/short)!=sig:diff.append(short)
        assert diff==(['lifecycle.py'] if tag in tags[:4] else [])
        vers=read('checks/'+tag+'_continuity.json')
        obs=d.get('observer')
        versions[tag]=dict(snapshot=str((d.p/'code').as_posix()),earlier_source_files=diff,controller_SHA256=digest(d.p/'source.sha256'),
                  binary=build['binary'],pid=obs['pid'],start=obs['start'],boot=(d.p/'boot').read_text().strip(),
                  exit=obs['returncode'],mode='science',native_steps=vers['steps'],physics37_sha256=vers['physics37_sha256'])
        archive[tag]=dict(N=len(d.parts),extra_ticks=config['extra_ticks'],command=(d.p/'arguments').read_text().strip(),
                       design=(d.p/'design.txt').read_text().strip())
        z=read('checks/'+tag+'_resources.json')
        procs.append(z)
        if tag!='A01':
            dual=read('checks/'+tag+'_dual.json')
            assert dual['fallback']==0 and dual['exact_packets']==dual['live_torque_matches']
            test.append(dual)
        totals.append(dict(tag=tag,N=len(d.parts),phase_progression=True,science=vers['result'],strict='NOT_TESTED',
                transitions=len(d.parts)-1,**project(vers,'steps physical_s task max_age_ms requests physics37_sha256'),
                **project(z,'wall_s peak_rss_kib disk_bytes'),JF_Ns=rows('tables/'+tag+'_costs.csv')[-1]['JF_Ns'],
                JM_Nms=rows('tables/'+tag+'_costs.csv')[-1]['JM_Nms']))
    write('config.json',dict(study='iHEAR-REP-2',direct_parent='../iHEAR-REP-1/runs/B03',parent_manifest_sha256=digest(FROZEN/'SHA256SUMS.txt'),
            source_baseline='../BAT-4B.4-D/edge',frozen_config_hash=digest(FROZEN/'config.json'),
            **project(base,'human task frequencies_Hz limits baseline_sha256 baseline_binary'),model=params,identifier='OFF',learning=False,
            executed_outbound_deg=[120,120],return_deg=[5,10],hold_s=.5,task_limit_s=30,mode='science',
            transition='natural except C01',capacity='6000*N+(N-1)*(10+extra_ticks)',allowed_N=[1,30],
            raw_block_frames=512,minimum_WSL_available_kib_before_start=5150000,archive_EOF_timeout_s=900,
            scientific_runs=archive,strict='NOT_TESTED',native_sha256=build['binary']))
    write('checks/versions.json',versions)
    save('sessions',totals);save('resources',procs);save('dual_coverage',test)
    for path in ('edge','providers','src','tools','scripts','baseline','spin','fixed'):
        for f in sorted(Path(path).rglob('*')):
            if f.is_file():
                old=FROZEN/f
                yield dict(file=f.as_posix(),REP1=digest(old) if old.exists() else '',REP2=digest(f),
                           status='new' if not old.exists() else ('same' if digest(old)==digest(f) else 'changed'))
def index():
    return sorted([p for p in Path('.').rglob('*') if p.is_file() and p!=Path('SHA256SUMS.txt')],key=lambda p:p.as_posix())
if __name__=='__main__':
    assert Path.cwd()==Path(__file__).resolve().parents[1]
    action=sys.argv[1]
    if action=='record':save('source_inventory',list(record()))
    elif action in ('seal','verify'):
        path=Path('SHA256SUMS.txt')
        if action=='seal':
            path.write_bytes(''.join(digest(f)+'  '+f.as_posix()+'\n' for f in index()).encode('utf8'))
        known={}
        for ln in path.read_text(encoding='utf8').splitlines():
            h,f=ln.split('  ',1);p=Path(f)
            assert not p.is_absolute() and '..' not in p.parts and p not in known
            known[p]=h
        assert set(index())==set(known),set(index())^set(known)
        for p,h in known.items():assert digest(p)==h,p
        print('PASS',len(known),'files',sum(f.stat().st_size for f in known),'bytes',digest(path))
    else:raise ValueError(action)
