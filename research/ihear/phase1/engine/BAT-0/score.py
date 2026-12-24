"""Segmented quadrature; the independent motion jets share one dynamics call."""
from world import *
from time import perf_counter_ns as clock
from collections import Counter
GL={k:tuple((z+1)/2 if j==0 else z/2 for j,z in enumerate(np.polynomial.legendre.leggauss(k))) for k in (5,8,16,48)}
NORM=np.deg2rad([75.,150.])
def norm(z):return np.sqrt(np.einsum('ij,ij->i',z,z))
def peaks(i,z,n):
    out=np.zeros(n)
    np.maximum.at(out,i,z)
    return out
def quad(b,n,split=True):
    m,l,r=b.parts(split)
    z,w=GL[n]
    return np.repeat(m,n),(l[:,None]+(r-l)[:,None]*z).ravel(),((r-l)[:,None]*w).ravel()
def summarize(b,i,t,w,jets,raw,res,historical=False,extra=False):
    q,v,a,j=jets; x=b.x;n=len(b.U)
    wc=raw+res
    mixed=wc if historical else np.where((t<C)[:,None],wc,raw)
    def integral(y):return np.bincount(i,w*y,minlength=n)
    Fq=norm(mixed[:,:3]);M=norm(mixed[:,3:])
    p=(q-x.ph.start)*x.sign
    rem=(1-p/x.ph.length).sum(1) if historical else ((x.ph.goal-q)*x.sign/SPAN).sum(1)
    a2=integral((a*a).sum(1));j2=integral((j*j).sum(1))
    ja=integral(((a/NORM)**2).mean(1));jj=integral(((j*C/NORM)**2).mean(1))
    jf=integral(Fq);jm=integral(M);jr=integral(rem)
    smooth=.0116722003556*(a2+.02**2*j2) if historical else .01*ja+.02*jj
    J=jf/200+.1*jr+smooth
    out=dict(J=J,JF=jf,JM=jm,rem=jr,a2=a2,j2=j2,Ja=ja,Jj=jj,time=b.end,
        force_mean=jf/b.end,angle_a_rms=np.sqrt(a2/b.end),jerk_rms=np.sqrt(j2/b.end))
    if extra:
        out.update(JFfull=integral(norm(raw[:,:3])),JFcarry=integral(norm(wc[:,:3])),
                   nearF=integral(Fq*(t<C)),farF=integral(Fq*(t>=C)))
    return out
def rescore(b,n,res,historical=False):
    i,t,w=quad(b,n,not historical)
    jets=b.eval(i,t);raw=FULL.calc('Full',*jets[:3])
    return summarize(b,i,t,w,jets,raw,res,historical,True)

def gaps(q):
    return np.array(list(ENV.margins(q).values())).T

def score(b,res,contract,stats,counts,details=False):
    tic=clock()
    n=len(b.U)
    i,t,w=quad(b,16)
    k,l,r=b.parts(True)
    near=l<C
    m=k[near];a=l[near];e=r[near]
    # Original near GL5 on each smooth piece, endpoints and both switch limits.
    ix=np.concatenate((i,k,k,np.repeat(m,5)))
    ts=np.concatenate((t,l,r,(a[:,None]+(e-a)[:,None]*GL[5][0]).ravel()))
    jets=b.eval(ix,ts)
    mid=clock()
    stats['evaluate']+=mid-tic
    raw=FULL.calc('Full',*jets[:3])
    counts['dyn_nodes']+=len(ix)
    counts['quad_nodes']+=len(i)
    if contract=='A':
        out=rescore(b,48,res,True)
        counts['dyn_nodes']+=48*len(b.parts(False)[0])
    else:
        out=summarize(b,i,t,w,tuple(z[:len(i)] for z in jets),raw[:len(i)],res,False,details)
    wc=raw+np.where((ts<=C)[:,None],res,0.)
    f=peaks(ix,np.maximum(norm(raw[:,:3]),norm(wc[:,:3])),n)
    M=peaks(ix,np.maximum(norm(raw[:,3:]),norm(wc[:,3:])),n)
    out.update(Fpeak=f,Mpeak=M)
    mech=(f<=200)&(M<=60)&np.isfinite(f+M+out['J'])
    cut=clock()
    stats['dynamics']+=cut-mid
    g=gaps(jets[0])
    counts['screen_nodes']+=len(ix)
    out['nominal_min']=-peaks_negative(ix,g.min(1),n)
    okgeo=out['nominal_min']>=b.x.floor
    if details:
        gg=gaps(jets[0]+b.x.offset)
        out['shift_sample']=-peaks_negative(ix,gg.min(1),n)
        # Jump of the two models at C, evaluated at one identical jet.
        k0=len(i)+len(k); ids=ix[k0:k0+len(k)][r==C]
        wr=raw[k0:k0+len(k)][r==C]
        jump=np.full(n,np.nan)
        jump[ids]=norm(wr[:,:3])-norm(wr[:,:3]+res[:3])
        out['jump']=jump
    stats['geometry']+=clock()-cut
    return out,np.where(~mech,'mechanics',np.where(~okgeo,'geometry','screened')).astype('<U32')

def peaks_negative(i,z,n):
    out=np.full(n,-np.inf)
    np.maximum.at(out,i,-z)
    return out

def continuous(b,j,offset=None,step=.005):
    n=int(np.ceil(b.end[j]/step))
    if n<1 or n>6000:return False,np.full(5,np.nan),0
    t=np.linspace(0,b.end[j],n+1)
    q=b.eval(np.full(len(t),j,dtype=int),t)[0]
    if offset is not None:q=q+offset
    if not np.isfinite(q).all() or (q[:,0]<0).any() or (q[:,0]>np.pi).any():
        return False,np.full(5,np.nan),len(t)
    # Global material-point curvature, including across a C2 join.
    lower=gaps(q).min(0)-K*(b.end[j]/n)**2/8
    # Guard floating evaluation of moving parts, incl. nearly vertical cylinders.
    lower[1:]-=5e-9
    return bool((lower>=(b.x.floor if offset is None else 0)).all()),lower,len(t)
