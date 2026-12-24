"""Counterfactual redistribution for the actual motion and exposure by pose."""
from common3 import *
def summarize():
    cap=read('checks/offline.json')['computed_caps']
    list_out=[];zones=[];maxima=[]
    for entry in read('checks/sessions.json'):
        if not entry['verified']:continue
        tag=entry['tag'];z,y,c=source(Data(tag),3)
        z=z[:20*c[1]+1];q=z[:,25:27];w=z[:,31:37]
        T=c[1]*.005
        tor=m.measured_tau(q,w);f=m.tangent(q,w);x=m.radial(q,w)
        mu=w[:,4];arm=m.r*np.sin(q[:,1])
        F=norm(w[:,:3]);M=norm(w[:,3:])
        assert abs(f-tor.sum(1)/m.L).max()<1e-9
        patch=norm(m.patches(q,w));e=norm(patch)
        weights=np.ones(len(z))*DT;weights[[0,-1]]*=.5
        for multiplier in [1.,1.05,1.1,1.2,1.3,1.5,2.]:
            case=m.bounds(q,tor,T,cap['Fmax'],cap['JM']*multiplier)
            list_out.append(dict(tag=tag,T=T,multiplier=multiplier,actual_JF=weights@F,actual_JM=weights@M,**case))
        h,k=np.degrees(q.T)
        for metric,out in [('F',F),('M',M),('surface',e),('patch',patch.max(1))]:
            i=out.argmax()
            maxima.append(dict(tag=tag,metric=metric,maximum=out[i],time=i*DT,hip=h[i],knee=k[i],
                moment_arm_m=arm[i],tau_hip=tor[i,0],tau_knee=tor[i,1],F=F[i],M=M[i],F_perp=f[i],F_radial=x[i],M_y=mu[i],
                peak_patch=patch[i].argmax(),peak_patch_N=patch[i].max(),surface=e[i],
                over95_time_s=weights@(out>=out[i]*.95)))
        for lo,hi in [(0,20),(20,40),(40,60),(60,80),(80,100),(100,125.1)]:
            weights2=weights*((h>=lo)&(h<hi))
            dur=weights2.sum()
            zones.append(dict(tag=tag,hip_min=lo,hip_max=hi,T=dur,JF=weights2@F,JM=weights2@M,
                 mean_k=weights2@k/dur,mean_ft=weights2@f/dur,mean_abs_fr=weights2@abs(x)/dur,
                 mean_abs_my=weights2@abs(mu)/dur,mean_arm=weights2@arm/dur,mean_F=weights2@F/dur,
                 mean_M=weights2@M/dur,mean_tau_h=weights2@tor[:,0]/dur,mean_tau_k=weights2@tor[:,1]/dur,
                 mean_surface=weights2@e/dur))
    save('actual_relaxation',list_out);save('hip_bins',zones);save('peaks',maxima)
if __name__=='__main__':summarize()
