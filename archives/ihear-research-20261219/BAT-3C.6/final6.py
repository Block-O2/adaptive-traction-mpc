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
def check_guard():
    samples=[]
    def check(label,expected):
        match=guard6.same(graph)
        assert match==expected and guarded(belief,cl)==original(belief,cl),label
        samples.append(dict(test=label,hit=match,correct=True))
    for i,row in enumerate(graph):
        if len(row)==5:
            v=row[0];old=v.copy();w=v.flags.writeable
            try:
                v.setflags(write=True);v.flat[-1]=np.nextafter(v.flat[-1],np.inf);check('bits'+str(i),False)
                v[...]=old;v.setflags(write=not w);check('flags'+str(i),False)
            finally:v.setflags(write=w)
        else:
            v,cls,pairs=row
            for attr in list(vars(v)):
                x=getattr(v,attr)
                if type(x) not in (float,int,np.ndarray) and not dataclasses.is_dataclass(x):continue
                try:
                    y=x+1 if type(x) in (float,int) else copy.deepcopy(x)
                    object.__setattr__(v,attr,y)
                    check(type(v).__name__+'.'+attr,False)
                finally:object.__setattr__(v,attr,x)
        check('restored'+str(i),True)
    b=copy.deepcopy(belief);b.beta[0]+=1
    assert guarded(b,cl)==original(b,cl)!=key
    samples.append(dict(test='model_replaced',hit=False,correct=True))
    put('raw/guard_tests.csv',samples)
    print('guard',len(samples),seal)
def main():
    print('snapshot',len(graph),'ns',seal)
    if sys.argv[1]=='logic':
        import equal6
        check_guard()
        # New process, no reuse of modified instances.
        run('logic5',[0,5],N,hook=equal6.Deep())
    elif sys.argv[1]=='fault':
        import fault6
        fault6.enable=lambda i:switch(5 if i==4 else i)
        fault6.main(5)
        for n in ['negative','stop']:
            assert Path('raw/'+n+'5.csv').read_bytes()==Path('raw/'+n+'0.csv').read_bytes()
        put('raw/cases5.csv',fault6.out)
    else:
        tag=sys.argv[1];arms=list(map(int,sys.argv[2]))
        run(tag,arms,N,int(sys.argv[3]),pace=len(arms)==1,postpone='defer' in sys.argv,warm=1)
if __name__=='__main__':main()
