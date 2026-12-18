"""Make one experimental source variant and the two P0 instrumented copies, once."""
from pathlib import Path
import shutil,hashlib,difflib
B=Path(__file__).resolve().parents[1]
p0=B.parent/'BAT-4B.2-P0'
A=B/'final'
old='if(due && a->count==19 && i>19-1) {'
new='if(due && a->count==19 && a->remaining==20 && i>=15) {'
def once(s,k,v):
    assert s.count(k)==1
    return s.replace(k,v)
def listing(p):return {x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in p.iterdir() if x.is_file()}
def build():
    assert listing(A)==listing(B.parent/'BAT-4B.1/final')==listing(p0/'final')
    for variant in ('spin','traced','spintrace'):
        trace='trace' in variant
        dest=B/variant
        shutil.copytree(p0/'traced' if trace else A,dest)
        src=(dest/'lane.cpp').read_bytes().decode()
        if trace:
            # P0 saved t-dt inside wait_release only. Also mark entry to its direct-spin alternative.
            src=once(src,old,old+'\n            z[0]=nanosec();')
        if variant.startswith('spin'):src=once(src,old,new)
        (dest/'lane.cpp').write_bytes(src.encode())
    for left,right in [('final','spin'),('traced','spintrace')]:
        a,b=listing(B/left),listing(B/right)
        assert a.keys()==b.keys() and [k for k in a if a[k]!=b[k]]==['lane.cpp']
        s,t=[(B/d/'lane.cpp').read_bytes().decode() for d in [left,right]]
        assert once(s,old,new)==t
        (B/'tables'/f'{left}_{right}.diff').write_bytes(''.join(difflib.unified_diff(s.splitlines(True),t.splitlines(True),left+'/lane.cpp',right+'/lane.cpp')).encode())
if __name__=='__main__':build()
