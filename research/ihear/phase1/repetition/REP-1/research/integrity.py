"""Produce a portable full evidence inventory. Run from iHEAR-REP-1, with -B."""
import argparse,csv,difflib,hashlib,json,platform,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
assert Path.cwd()==root
base=Path('../BAT-4B.4-D')
idx=Path('SHA256SUMS.txt')
def file_hash(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        while block:=f.read(1048576):h.update(block)
    return h.hexdigest()
def write(p,s):
    Path(p).write_bytes(s.encode('utf-8'))
def dump(p,o):
    write(p,json.dumps(o,indent=2,ensure_ascii=False)+'\n')
def read(p):return json.loads(Path(p).read_bytes())
def files():
    return sorted([p for p in Path('.').rglob('*') if p.is_file() and p!=idx],key=lambda p:p.as_posix())
def record():
    import numpy,matplotlib
    anchor=base/'baseline/manifest.json'
    m=read(anchor)
    assert file_hash(anchor)=='e0d5c4b2207f0012c52fe2b41586f22962cc82b2a639f5c9186469ae9f762aab'
    assert len(m['files'])==109 and file_hash(base/m['so'])==m['binary']
    diff=[];changes=[]
    additions=[Path('edge/rep_grid.py'),Path('edge/repetition.py')]
    for k,h in sorted(list(m['files'].items())+[(p.as_posix(),None) for p in additions]):
        path=Path(k)
        src=base/path
        if h:assert file_hash(src)==h,k
        current=file_hash(path)
        state='added' if not h else 'same' if current==h else 'modified'
        changes.append(dict(file=k,state=state,frozen_sha256=h,rep_sha256=current))
        if state!='same':
            before=src.read_text(encoding='utf8').splitlines(True) if h else []
            now=path.read_text(encoding='utf8').splitlines(True)
            diff.extend(difflib.unified_diff(before,now,fromfile='a/'+k if h else '/dev/null',tofile='b/'+k))
    assert sum(v['state']=='modified' for v in changes)==10
    with open('evidence/source_delta.csv','w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,changes[0])
        w.writeheader();w.writerows(changes)
    write('evidence/D_to_REP1.diff',''.join(diff))
    build=read('results/build.json')
    assert build['binary']==file_hash(Path(m['so']))
    srcs={}
    for p in sorted(Path('runs').iterdir()):
        if not p.is_dir():continue
        variants={}
        for label in ('source','abi'):
            for row in (p/(label+'.sha256')).read_text().splitlines():
                h,k=row.split('  ',1)
                r=Path('edge')/Path(k).name if label=='source' else Path(k)
                origin=r
                if file_hash(r)!=h:
                    r=next(t for t in Path('evidence').glob('rev*/'+r.name) if file_hash(t)==h)
                    variants[origin.as_posix()]=r.as_posix()
                assert file_hash(r)==h
        s=read(p/'shutdown.json')
        srcs[p.name]=dict(earlier_sources=variants,abi=True,steps=s['step'],closed=s['closed'],
                          status=s['status'],first=s['first'] and s['first']['message'],
                          arguments=(p/'arguments').read_text().strip())
    dump('checks/versions.json',srcs)
    hand=Path('../BAT-3C.2/evidence/D5b/runs/B/D_HANDOFF.json')
    lab=read(hand)['all_limits']
    p=Path('runs/B03')
    assert read(p/'rep_config.json')['goal']==lab['outbound_goal_target_rad']
    conf=dict(study='iHEAR-REP-1',domain='MuJoCo only',base='BAT-4B.4-D/edge',
        baseline_manifest=str(anchor.as_posix()),baseline_sha256=file_hash(anchor),
        baseline_binary=m['binary'],rep_binary=build['binary'],frozen_task_source=hand.as_posix(),
        task_source_sha256=file_hash(hand),task=lab,human='P00 nominal',identity=read(p/'identifier_off.json'),
        learning=False,live_identifier=False,user_table_outbound_deg=[120,90],executed_outbound_deg=[120,120],
        knee_90_tested=False,frequencies_Hz=dict(planner=20,feedback=200,physics=4000),limits=read(p/'limits.json'),
        cases={name:read(Path('runs')/name/'rep_config.json') for name in ['A03','B03','C03']},
        active_timing=['diagnostic02','enforce02','diagnostic03','enforce03'],
        capacity='6000*n+(n-1)*(10+extra_ticks)',allowed_physics_n=[1,2],dry_index_n=30)
    dump('config.json',conf)
    env=dict(wsl='Ubuntu-Research-Verify',runtime=m['runtime'],external_revisions=m['external_revisions'],
         compile=build,affinity=dict(control=15,worker=23,native=10,sampler=6),
         cpu=read(p/'host.json')['cpu_model'],analysis=dict(python=sys.version,exe=sys.executable,
         os=platform.platform(),numpy=numpy.__version__,matplotlib=matplotlib.__version__),
         run_environment_refs=['run.sh','tools/off.sh','runs/*/arguments','runs/*/host.json','runs/*/observer.json',
                               'runs/*/threads.csv','baseline/inputs.csv'])
    dump('evidence/environment.json',env)
    print('frozen files verified',len(m['files']),'source and ABI checks',len(srcs))

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['record','seal','verify'])
    a=parser.parse_args().action
    if not __debug__:raise RuntimeError('Assertions required')
    if a=='record':return record()
    if a=='seal':
        write(idx,''.join(file_hash(p)+'  '+p.as_posix()+'\n' for p in files()))
    known={}
    for line in idx.read_text(encoding='utf8').splitlines():
        digest,name=line.split('  ',1)
        p=Path(name)
        assert not p.is_absolute() and '..' not in p.parts and p not in known
        known[p]=digest
    actual=set(files())
    missing=set(known)-actual
    changed=[str(p) for p in known if p in actual and file_hash(p)!=known[p]]
    extra=actual-set(known)
    if missing or changed or extra:raise RuntimeError(dict(missing=list(map(str,missing)),changed=changed,extra=list(map(str,extra))))
    print('PASS',len(known),'files',sum(p.stat().st_size for p in known),'bytes. SHA256SUMS.txt',file_hash(idx))

if __name__=='__main__':main()
