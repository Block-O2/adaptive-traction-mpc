"""Lossless archive of completed native journals. Verify round-trip SHA before retiring plain scratch copy."""
from pathlib import Path
import gzip,hashlib,json,shutil
R=Path(__file__).resolve().parent
def digest(f):
    h=hashlib.sha256()
    for block in iter(lambda:f.read(2**20),b''):h.update(block)
    return h.hexdigest()
def pack(p):
    dest=p.with_suffix(p.suffix+'.gz');tmp=dest.with_suffix('.part')
    with p.open('rb') as src,gzip.open(tmp,'wb',compresslevel=3) as out:shutil.copyfileobj(src,out,2**20)
    with gzip.open(tmp,'rb') as src,p.open('rb') as plain:assert digest(src)==digest(plain)
    tmp.replace(dest)
    p.unlink()
def sweep():
    for p in R.glob('*/runs/*/native/runtime_artifacts.json'):
        if (p.parents[1]/'run.json').is_file() and p.stat().st_size>10**6:pack(p)
if __name__=='__main__':sweep()

