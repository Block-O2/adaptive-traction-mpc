"""A5 replaces exactly three model serializations only on verified graph identity."""
from service6 import *
import service6,guard6,dataclasses,types
import speed,revised,handoff
def snapshot_key(*roots):
    rows=[];seen=set()
    def visit(v):
        if id(v) in seen:return
        seen.add(id(v))
        if type(v) in (int,float,bool,str,bytes,np.float64,type(None)):return
        if type(v)==tuple:
            for i in v:visit(i)
        elif type(v)==np.ndarray:
            assert v.dtype==np.dtype('float64') and v.flags.c_contiguous and not v.dtype.metadata
            rows.append((v,v.dtype,v.shape,v.flags.num,v.tobytes()))
        else:
            assert dataclasses.is_dataclass(v) and hasattr(v,'__dict__'),type(v)
            attrs=vars(v)
            rows.append((v,type(v),tuple(item for pair in attrs.items() for item in pair)))
            for i in attrs.values():visit(i)
    for root in roots:visit(root)
    return tuple(rows)
before=now();graph=snapshot_key(belief,cl)
original=handoff.model_key
assert original is revised.model_key and original(belief,cl)==key and guard6.same(graph)
seal=now()-before
def guarded(b,c):
    if b is belief and c is cl and guard6.same(graph):
        stats['content_equal']+=1
        return key
    stats['full_key']+=1
    return original(b,c)
def switch(i):
    speed.enable(i)
    handoff.model_key=revised.model_key=guarded if i==5 else original
service6.enable=switch
