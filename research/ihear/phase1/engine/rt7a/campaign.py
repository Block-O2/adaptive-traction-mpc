"""Each process has separate files, CPU allocation and native lane. Scientific clock."""
from matrix import Path,locked,dump,digest,read
import json,os,subprocess,sys,shutil,time,datetime
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
P=locked()
label,arm,*names=sys.argv[1:]
assert label.isalnum() and arm in ('support','gravity','anchor','split','local')
nine='Bm Tm Br Tr Bc Tc Ty C11 C14'.split()
base=Path('runs')/label
base.mkdir(exist_ok=True)
sources=[Path(n) for n in ('campaign.py','matrix.py','lab.sh','livebind.py','liveid.py','push.inc')]
for d in ['edge','providers','work','src','shadow']:
    sources.extend(f for f in sorted(Path(d).glob('*')) if f.is_file())
sources.extend(sorted(Path('.').glob('cd_*.py')))
sources.extend(map(Path,['continuous.py','series.py','release.py','reliability.py','cd_cases.json','cd_lock.json']))
source_record={p.as_posix():digest(p) for p in sources}
version=Path('versions')/label
if not version.exists():
    version.mkdir()
    for src in sources:
        dst=version/src
        dst.parent.mkdir(exist_ok=True)
        shutil.copyfile(src,dst)
    dump(version/'manifest.json',dict(arm=arm,sources=source_record))
assert read(version/'manifest.json')==dict(arm=arm,sources=source_record)
slots=Queue()
for item in [('4,6',8,9),('12,14',16,17),('20,22',18,19),('24,25',27,28)]:slots.put(item)

def execute(tag):
    j=P['jobs'][tag]
    root=base/tag
    root.mkdir()
    dump(root/'job.json',j)
    dump(root/'source.json',dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),lock=digest('lock.json'),
        arm=arm,label=label,sources=source_record))
    assert not j['history']
    dump(root/'anatomy.json',P['bodies'][j['person']])
    dump(root/'measurement.json',{k:v for k,v in j.items() if k.startswith(('seed','noise','bias'))})
    for cpp in Path('edge').glob('*.cpp'):shutil.copyfile(cpp,root/cpp.name)
    if j['push_N']:
        code=(root/'lane.cpp').read_text()
        anchor='for(int i=0;i<m->nv;i++)d->qfrc_applied[i]+=force_buf[i];'
        assert code.count(anchor)==1
        force=Path('push.inc').read_text()
        for key in ['start_s','width_s','push_N']:force=force.replace('@'+key,str(j[key]))
        (root/'lane.cpp').write_text(code.replace(anchor,anchor+force))
    pair,physics,shadow=slots.get()
    t=time.monotonic()
    try:
        env=dict(os.environ,C1_PERSON=j['person'],C1_SCALE=str(j['scale']),C1_ARM=arm,C1_SHADOW=j['tap'],
            CPU_PAIR=pair,PHYS_CPU=str(physics),SHADOW_CPU=str(shadow),
            CL_RUN=str(root.resolve()))
        args=['bash','lab.sh','edge/controller.py','20','3000','9','10','science','mirror','oracle']
        with (root/'log').open('w') as f:
            rc=subprocess.run(args,env=env,stdout=f,stderr=subprocess.STDOUT).returncode
        (root/'exit').write_text(str(rc))
        why=(read(root/'first_error.json')['message'] if (root/'first_error.json').exists() else
             read(root/'D_RESULT.json')['status'] if (root/'D_RESULT.json').exists() else 'inspect')
        print(tag,rc,why,round(time.monotonic()-t,2),flush=True)
    finally: slots.put((pair,physics,shadow))

if __name__=='__main__':
    jobs=nine if names==['nine'] else (list(P['jobs']) if names==['rest'] else names)
    assert jobs and all(k in P['jobs'] for k in jobs)
    jobs=[k for k in jobs if not (base/k).exists()]
    with ThreadPoolExecutor(slots.qsize()) as pool:list(pool.map(execute,jobs))
