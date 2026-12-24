"""Compile the actual granted polynomials, not discarded plans, for offline comparisons."""
from common3 import *
from fractions import Fraction
def extract(d,n):
    a,h,t,b=d.parts[n-1]
    ids={v['digest']:int(v['k']) for v in d.plans if a<=int(v['k'])<b and v['kind']!='rest'}
    refs={}
    for row in stream_lines(d.raw/'schedules.jsonl.gz'):
        if row['digest'] in ids:
            refs[ids[row['digest']]]=row
        if len(refs)==len(ids):break
    assert len(refs)==len(ids)
    z,u,cuts=source(d,n)
    def compile_segment(l,r):
        pieces=[]
        def poly(k,H,base,sign,coef):
            mat=np.zeros((7,2))
            for j,c in enumerate(coef):
                mat[:len(c),j]=[float(Fraction(x))*sign[j] for x in c]
            mat[0]+=base
            pieces.append([k,H,*mat.ravel()])
        s=u[l-a,:2]
        poly(0.,1.,s,[1,1],[[],[]])
        for k,x in sorted(refs.items()):
            if not l<=k<r:continue
            p=(k-l)*.005
            sign=np.sign(np.subtract(x['goal'],x['start']))
            for piece in x['pieces']:
                if p>=(k-l)*.005+.05-1e-11:break
                dur=float(Fraction(piece['T']))
                poly(p,dur,x['start'],sign,piece['coef'])
                p+=dur
            if x['duration']<=.05+1e-10:
                poly((k-l)*.005+x['duration'],1.,x['target'],sign,[[],[]])
        out=np.array(pieces)
        assert np.diff(out[:,0]).min()>0
        actual=sample(out,np.arange(r-l+1)*.005)
        err=abs(actual[:,:6]-u[l-a:r-a+1]).max(axis=0)
        assert err.max()<1e-9,err
        return out,err
    p,e1=compile_segment(a,h);s,e2=compile_segment(t,b)
    np.savez('data/anchor.npz',D=p,R=s,ref=u,z=z,cuts=cuts)
    write('checks/poly.json',dict(repetition=n,granted=len(refs),pieces=[len(p),len(s)],max_errors=[e1,e2]))
def sample(p,t,scale=1):
    i=np.searchsorted(p[:,0],t+2e-12,side='right')-1
    H=p[i,1];s=((t-p[i,0])/H)[:,None]
    A=p[:,2:].reshape(-1,7,2)
    res=[]
    for j in range(4):
        w=A[i,-1]
        for l in range(A.shape[1]-2,-1,-1):
            w=w*s+A[i,l]
        res.append(w*(scale/H[:,None])**j)
        A=A[:,1:]*np.arange(1,A.shape[1])[None,:,None]
    return np.column_stack(res)
if __name__=='__main__':extract(load_rep2(),6)
