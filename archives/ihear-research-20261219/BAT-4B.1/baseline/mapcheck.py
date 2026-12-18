"""Compare only the reference map inputs. No command or future sample."""
from lean import *
import dataclasses,enum
def tree(x,origin=''):
    a={}
    def visit(y,k,depth):
        if depth>16:raise ValueError(k)
        t=type(y)
        if t in (str,int,float,bytes,complex,bool,type(None)) or isinstance(y,(np.generic,enum.Enum)):
            a[k]=str(t)+' '+repr(y)
        elif t is np.ndarray:
            a[k]=f'{y.dtype.str} {y.shape} {y.flags.num} {y.strides} '+hashlib.sha256(y.tobytes()).hexdigest()
        elif t in (list,tuple):
            a[k]=str(t)+str(len(y))
            for i,z in enumerate(y):visit(z,k+'.'+str(i),depth+1)
        else:
            v=y if t is dict else vars(y)
            a[k]=str(t)+' '+str(list(v))
            for i,z in v.items():visit(z,k+'.'+str(i),depth+1)
    visit(x,origin,0);return a
def keys(x):return hashlib.sha256(pickle.dumps(x,5)).hexdigest()
def check(loc):
    d=loc['runtime']
    x=d['contract'];c=rt.HumanWaypointMPCShadowContractV1(lab.spec,lab.mo,lab.alloc)
    r=loc['reference_state']
    y=rt._candidate('BAT_stationary',upper.OUT,r[:2],r[2:],x.spec)
    items={'spec':(x.spec,c.spec),'model':(x.human_model,c.human_model),'allocator':(x.cuff_allocator,c.cuff_allocator),
      'belief':(loc['updater'].snapshot(),lab.belief),'clearance':(loc['clearance'],lab.cl),
      'mapping':(x.prepare(y),c.prepare(y))}
    for key,(left,right) in items.items():
        a=tree(left);b=tree(right)
        diff={k:[a.get(k),b.get(k)] for k in set(a)|set(b) if a.get(k)!=b.get(k)}
        print(key,type(left),len(a),len(b),len(diff),keys(left)==keys(right),list(diff)[:5])
        store(key+'.json',dict(left=a,right=b,diff=diff))
    print('bind',x.human_model is d['model'],x.cuff_allocator is d['allocator'],x.spec is loc['spec'])
    for func,file in [(x.prepare,'prepare'),(speed.hw.solve_loaded_hold_equilibrium,'hold'),(x._validate_candidate,'validate'),
                   (type(x.human_model),'model'),(type(d['supervisor']),'super'),(x.command,'command')]:
        (out/(file+'.txt')).write_text(inspect.getsource(func))
    return True
if __name__=='__main__':
    with shifted(16):start(check)
