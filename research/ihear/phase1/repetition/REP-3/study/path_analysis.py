"""Alignment and two crossed clocks. Geometry preserved by analytic composition."""
from screen import *
def jet_chain(J,w):
    p,v,a,j=np.split(J,4,axis=1)
    z,d,e,f=np.split(w,4,axis=1)
    return np.c_[p,v*d,a*d**2+v*e,j*d**3+3*a*d*e+v*f]
def arc_warp(source,clock,rho,sigma):
    g=np.arange(len(source))*DT
    x=np.interp((1-rho)*sh.progress(clock)+rho*grid,(1-rho)*sh.progress(source)+rho*grid,grid)
    # Gaussian smoothing of the inverse CDF in normalized phase. Linear extension via reflection.
    st=20
    u=np.arange(-np.ceil(5*sigma/.005),np.ceil(5*sigma/.005)+1)*.005
    y=np.pad(x[::st],len(u)//2,mode='reflect',reflect_type='odd')
    gauss=np.exp(-.5*(u/sigma)**2); gauss/=gauss.sum()
    n=u/sigma
    w=np.column_stack([np.convolve(y,f*gauss,'valid')*T for f in (1,-n/sigma,(n**2-1)/sigma**2)])
    # Correct finite stencil bias on constants, preserve knots at 0 and T.
    w[:,2]-=w[:,0]*np.sum(gauss*(n**2-1)/sigma**2)
    w[0,0]=0;w[-1,0]=T
    warp=sh.evaluate(np.repeat(w,2,axis=1),T,g,True)[:,::2]
    assert warp[:,1].min()>0
    return warp
def cross():
    out=[];fx=[];extra={}
    for rho,sigma in [(.02,.08),(.05,.12),(.1,.16)]:
        A=arc_warp(orig,mirror,rho,sigma)
        B=arc_warp(mirror,orig,rho,sigma)
        z={'DD':orig,'DM':jet_chain(sample(P['D'],A[:,0]),A),
            'MD':jet_chain(sample(P['R'],U*(1-B[:,0]/T),-U/T),B),'MM':mirror}
        rows={}
        for name,x in z.items():
            row=check(x,T)[0]
            rows[name]=row
            match=sh.progress(orig if name[1]=='D' else mirror)
            out.append(dict(geometry=name[0],clock_source=name[1],regularization=rho,sigma_s=sigma,
                arc_progress_error=np.max(abs(sh.progress(x)-match)),**row))
        for metric in ['JF','JM','Favg','Fmax','jRMS','ft']:
            dd,dm,md,mm=[rows[k][metric] for k in z]
            fx.append(dict(metric=metric,rho=rho,sigma=sigma,total=mm-dd,geometry=.5*(md-dd+mm-dm),clock=.5*(dm-dd+mm-md),
                       geometry_at_D=md-dd,clock_on_D=dm-dd,interaction=mm-md-dm+dd))
        if rho==.05:extra=z
    save('arc_cross',out);save('arc_effects',fx)
    np.savez('data/crossed.npz',**extra)
def paths():
    A=orig.copy();B=mirror.copy()
    u=grid
    points={};summary=[]
    def write_row(label,x,y,z):
        diff=np.rad2deg(x-y)
        pk=norm(diff).argmax();l=abs(diff[:,1]).argmax()
        summary.append(dict(alignment=label,rms_deg=m.rms(norm(diff)),peak_deg=norm(diff)[pk],peak_at=z[pk],hip_D=np.degrees(x[pk,0]),
           hip_M=np.degrees(y[pk,0]),knee_D=np.degrees(x[pk,1]),knee_M=np.degrees(y[pk,1]),dk_peak_deg=abs(diff[l,1]),dk_at=z[l]))
        points[label]=np.c_[z,np.rad2deg(x),np.rad2deg(y)]
    def xy(x,key,z):return np.array([sh.bykey(key,v,z) for v in x[:,:2].T]).T
    write_row('seconds',A[:,:2],sample(P['R'],U-T*grid)[:,:2],grid*T)
    write_row('phase',A[:,:2],B[:,:2],grid)
    common=np.deg2rad(np.linspace(5.5,120,11451))
    write_row('hip',xy(A,A[:,0],common),xy(B,B[:,0],common),np.degrees(common))
    def line(x):return (x[:,:2]-A[0,:2])@(A[-1,:2]-A[0,:2])/np.sum((A[-1,:2]-A[0,:2])**2)
    write_row('chord',xy(A,line(A),u),xy(B,line(B),u),u)
    write_row('arc',xy(A,sh.progress(A),u),xy(B,sh.progress(B),u),u)
    save('alignment',summary);np.savez('data/alignment.npz',**points)
    stats=[]
    for title,X,T0 in [('D',A,T),('M',scale(B,U/T),U)]:
        Y=np.degrees(X);H,K,v,w,ah,ak=Y[:,:6].T
        s=np.linspace(0,T0,len(Y));mask=v>=5
        row=dict(curve=title,T=T0,arclen_deg=norm(np.diff(Y[:,:2],axis=0)).sum(),
          knee60=np.interp(60,points['hip'][:,0],points['hip'][:,2 if title=='D' else 4]),
          speed_ratio_median=np.median(w[mask]/v[mask]),speed_ratio_p95=np.percentile(w[mask]/v[mask],95),
          knee_plateau_s=intg((w<.1).astype(float),T0),hip_limit_s=intg((v>22.49).astype(float),T0))
        for label,val in [('knee_plus1',K>=11),('knee_plus5',K>=15),('knee_v5',w>=5),('hip95',H>=5.5+.95*114.5),
                     ('knee95',K>=10+.95*110),('both119',(H>=119)&(K>=119)),('hip_vmax',v>.99*v.max()),('knee_vmax',w>.99*w.max())]:
            i=val.argmax();row.update({label+'_s':s[i],label+'_hip':H[i],label+'_knee':K[i],label+'_phase':u[i]})
        for key,x in [('h',ah),('k',ak)]:
            row[key+'_acc_s']=intg((x>1).astype(float),T0);row[key+'_brake_s']=intg((x<-1).astype(float),T0)
        for key,x in [('hip',v),('knee',w)]:
            row[key+'_finish_s']=s[np.flatnonzero(x>.1)[-1]]
        stats.append(row)
    save('milestones',stats)
if __name__=='__main__':paths();cross()
