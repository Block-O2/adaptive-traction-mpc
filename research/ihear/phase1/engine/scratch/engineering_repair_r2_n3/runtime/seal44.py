import hashlib,json,os,tarfile,shutil
from pathlib import Path
root=Path(__file__).resolve().parent
d=Path(os.environ['P43_DATA'])
with tarfile.open(d/'source44_final.tgz','w:gz') as archive:
    for p in sorted(root.rglob('*')):
        if p.is_file() and p.suffix in {'.py','.cpp','.sh','.so'}:
            archive.add(p,p.relative_to(root))
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda:f.read(4<<20),b''):h.update(block)
    return h.hexdigest()
files={str(p.relative_to(d)):dict(bytes=p.stat().st_size,sha256=sha(p)) for p in sorted(d.rglob('*'))
       if p.is_file() and p.name!='sha256_final44.json'}
(d/'sha256_final44.json').write_text(json.dumps(dict(files=files,
    free_bytes={name:shutil.disk_usage('/mnt/'+name).free for name in ('c','d')}),indent=1))
print('Archived',len(files),'files',sum(x['bytes'] for x in files.values()),flush=True)
