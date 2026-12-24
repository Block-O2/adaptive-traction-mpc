from pathlib import Path
import sys
sys.path[:0]=[str(Path('research').resolve()),str(Path('edge').resolve())]
from records import *
import shapes as sh
import mechanics as m
DT=.00025
def load_rep2():
    base=Path.cwd()
    try:
        os.chdir('../iHEAR-REP-2')
        d=Data('R30')
    finally:os.chdir(base)
    d.p=Path('../iHEAR-REP-2')/d.p;d.raw=Path('../iHEAR-REP-2')/d.raw;d.runtime=d.p/'native/chunks'
    return d
def source(d,rep):
    a,h,t,b=d.parts[rep-1]
    z,u,*_=d.interval(a,b)
    return z,u,np.array([0,h-a,t-a,b-a])
def intg(x,T):
    return np.trapezoid(x,dx=T/(len(x)-1),axis=0)
def wr_metrics(w,T):
    F=norm(w[:,:3]);M=norm(w[:,3:])
    return dict(T=T,JF=intg(F,T),JM=intg(M,T),Favg=intg(F,T)/T,Mavg=intg(M,T)/T,Fmax=max(F),Mmax=max(M),
        Fp05=np.percentile(F,5),Fp50=np.median(F),Fp95=np.percentile(F,95),Fstd=np.std(F),
        Fpeak_s=F.argmax()*T/(len(F)-1),Mpeak_s=M.argmax()*T/(len(M)-1))
def kine(q,v,a,j):
    r={}
    for k,x in zip(['q','v','a','j'],[q,v,a,j]):
        u=np.degrees(x)
        r[k+'RMS']=m.rms(u);r[k+'Max']=np.abs(u).max()
        for i,w in enumerate('hk'):
            r[k+w+'RMS']=m.rms(u[:,i]);r[k+w+'Max']=abs(u[:,i]).max()
    return r
def integrals(q,tau,W,T):
    ft=m.tangent(q,W);fr=m.radial(q,W);p=m.r*np.sin(q[:,1])
    return dict(ft=intg(ft,T)/T,fr=intg(fr,T)/T,abs_fr=intg(abs(fr),T)/T,
        arm=intg(p,T)/T,arm_peak=p.max(),abs_My=intg(abs(W[:,4]),T)/T,
        tau_h_abs=intg(abs(tau[:,0]),T),tau_k_abs=intg(abs(tau[:,1]),T),
        tau_h_pk=abs(tau[:,0]).max(),tau_k_pk=abs(tau[:,1]).max())
def pareto(rows,keys=('JF','JM')):
    a=np.array([[r[k] for k in keys] for r in rows])
    return [not np.any(np.all(a<=r+1e-8,axis=1)&np.any(a<r-1e-8,axis=1)) for r in a]
