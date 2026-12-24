"""Continuous geometry/time alternatives. Supplemental controls, no claim of closed feasibility."""
from path_analysis import *
def mapping(width):
    Y=mirror[::20]
    centers=(Y[1:,0]+Y[:-1,0])/2
    weights=np.diff(Y[:,1])
    use=weights>0
    centers=centers[use];weights=weights[use]
    out=np.empty((len(orig),4))
    # Weighted integrated compact kernel. No inverse speed at either endpoint.
    for l in range(0,len(orig),400):
        z=(orig[l:l+400,0,None]-centers)/width
        u=np.clip(.5+.5*z,0,1)
        out[l:l+400,0]=(u**3*(10+u*(-15+6*u)))@weights
        out[l:l+400,1]=(30*u**2*(1-u)**2)@weights/(2*width)
        out[l:l+400,2]=(60*u*(1-u)*(1-2*u))@weights/(2*width)**2
        out[l:l+400,3]=(60*(1-6*u+6*u**2)*(abs(z)<1))@weights/(2*width)**3
    out[:,0]-=out[0,0]
    out*=(Y[-1,1]-Y[0,1])/out[-1,0];out[:,0]+=Y[0,1]
    x=orig.copy();x[:,1::2]=jet_chain(np.repeat(out,2,axis=1),orig[:,::2])[:,::2]
    return x
def study():
    w=arc_warp(orig,mirror,.05,.12)
    exact=jet_chain(sample(P['D'],w[:,0]),w)
    result=[];series={}
    base=check(orig,T)[0]
    for name,raw,x in [('G',trace('G'),mapping(np.deg2rad(5))),('T',trace('T'),exact)]:
        F=max(1,np.max(abs(x[:,2:4])/sh.V),np.sqrt(np.max(abs(x[:,4:6])/sh.ACC)))
        for kind,y,dur in [('raw_5ms',raw,T),('continuous',x,T),('min_uniform',scale(x,F),T*F)]:
            z=delta(check(y,dur)[0],base)
            result.append(dict(type=name,repair=kind,ratio=dur/T,change_from_raw_deg=m.rms(np.degrees(raw[:,:2]-y[:,:2])),
                dq_peak_delta_deg=np.degrees(abs(raw[:,:2]-y[:,:2]).max()),**z))
            series[name+'_'+kind]=y
    save('geometric_repairs',result);np.savez('data/geometric_repairs.npz',**series)
if __name__=='__main__':study()
