"""Isolated profile only. No latency, CPU, or pass claims from this run."""
from pathlib import Path
import os,sys,runpy,hashlib,collections,csv,ast,json,types
import unittest.mock as mock
dest=Path(os.environ['CL_RUN'])
root=dest.parents[1]
entry=Path(sys.argv[1]).resolve()
sys.path[0]=str(entry.parent)
sys.argv=sys.argv[1:]
reads=set()
parent=os.getpid()
def pathstr(p):
    return str(p.resolve()) if isinstance(p,Path) else str(p)
calls=collections.Counter()
def record(k,depth=2):
    if os.getpid()!=parent:return
    f=sys._getframe(depth)
    calls[(k,f.f_code.co_filename,f.f_lineno)]+=1
def audit(kind,args):
    if kind=='open':
        path,mode,flags=args
        if isinstance(path,(str,bytes)) and not flags & (os.O_WRONLY|os.O_RDWR) and os.getpid()==parent:
            reads.add(os.fsdecode(path))
    elif kind=='function.__new__':record('FunctionType')
    elif kind=='exec' and isinstance(args[0],types.CodeType) and args[0].co_filename.startswith('<'):
        record('exec')
hook=mock._patch.__enter__
def enter(self):
    record('patch')
    return hook(self)
mock._patch.__enter__=enter
sys.addaudithook(audit)
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def write(name,head,data):
    with (dest/name).open('w',newline='') as h:
        w=csv.writer(h);w.writerow(head);w.writerows(data)
try:runpy.run_path(str(entry),run_name='__main__')
finally:
    records=sorted(calls.items())
    seen=reads.copy()
    loaded={'__main__':entry}
    for k,v in list(sys.modules.items()):
        if getattr(v,'__file__',None):loaded[k]=Path(v.__file__).resolve()
    write('bindings.csv',['action','file','line','hits'],[[*k,v] for k,v in records])
    def relevant(p):
        return str(p).startswith((str(root.parent)+'/','/home/research/coding/')) and p.is_file()
    write('modules.csv',['name','path','sha256'],[[k,p,sha(p)] for k,p in sorted(loaded.items()) if relevant(p)])
    def files():
        paths=set(Path(r).resolve() for r in seen if r and not r.startswith(('/proc/','/sys/','/dev/')))
        for p in sorted(paths):
            if not relevant(p) or dest in p.parents or '__pycache__' in p.parts:continue
            if str(p).startswith(str(root/'raw')):continue
            yield p,p.stat().st_size,sha(p)
    write('reads.csv',['path','bytes','sha256'],files())
    print('PROFILE',entry,len(loaded),len(seen))

