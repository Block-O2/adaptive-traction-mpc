"""Nonlinear attribution on actual human trajectories. No controller or sensor input."""
from common3 import *
from poly import sample
import math
from itertools import combinations
Ph=['OUT','HOLD','RET']
def analyze():
    d=load_rep2();rr=[];full=[];M=[];raw={};part=[];matched=[]
    P=np.load('data/anchor.npz')
    for rep in [6,7,12,18,24,30]:
        z,x,cuts=source(d,rep)
        for tag,l,r in zip(Ph,cuts,cuts[1:]):
            T=(r-l)*.005;t=np.linspace(0,T,(r-l)*20+1)
            w=z[l*20:r*20+1];ref=x[l:r+1]
            q,v,a=np.split(w[:,25:31],3,axis=1);W=w[:,31:37]
            row=dict(rep=rep,phase=tag,**wr_metrics(W,T))
            rr.append(row)
            if rep!=6:continue
            u=sample(P['D' if tag=='OUT' else 'R'],t) if tag!='HOLD' else np.tile(np.r_[ref[0],0,0],(len(t),1))
            assert abs(u[::20,:6]-ref).max()<1.e-9
            delta=np.rad2deg((q[::20]-ref[:,:2])[:-1])
            J=np.diff(a,axis=0)/DT
            tau_phys=m.measured_tau(q,W)
            tr=lambda val:intg(val,T)
            F=norm(W[:,:3])
            peak=F.argmax()
            power_robot=(w[1:,7:13]*w[1:,19:25]).sum(1)
            row.update(**kine(q,v,a,J),**integrals(q,tau_phys,W,T),**m.surface(q,W),**{'ref_'+k:y for k,y in kine(*np.split(u,4,axis=1)).items()},
                peak_h=np.degrees(q[peak,0]),peak_k=np.degrees(q[peak,1]),min_gap_mm=w[:,2:7].min()*1000,
                min_mobile_mm=w[:,3:7].min()*1000,torque_use=(abs(w[1:,7:13])/np.array(d.get('limits')['torque'])).max(),
                track_h_rms=m.rms(delta[:,0]),track_k_rms=m.rms(delta[:,1]),track_h_max=abs(delta[:,0]).max(),track_k_max=abs(delta[:,1]).max(),
                robot_work_J=power_robot.sum()*DT,robot_positive_J=np.maximum(0,power_robot).sum()*DT)
            ii=F>=np.percentile(F,90)
            for name,y in [('time',t),('hip',np.degrees(q[:,0])),('knee',np.degrees(q[:,1]))]:
                row.update({f'top10_{name}_{e}':v0 for e,v0 in zip(('min','max'),[y[ii].min(),y[ii].max()])})
            full.append(row.copy())
            raw[tag+'_ref']=u;raw[tag+'_physics']=w;raw[tag+'_jerk']=J
            for sign in ([1,-1] if tag!='HOLD' else [1]):
                y=q[::sign];dy=v[::sign]*sign;ddy=a[::sign]
                label=tag if sign==1 else tag+'_rev'
                comp=m.terms(y,dy,ddy);tau=sum(comp.values());pred=m.allocate(y,tau)
                power=(dy*tau).sum(1)
                energy=m.energy(y,dy)
                de={key:e[-1]-e[0] for key,e in energy.items()}
                output=dict(path=label,**wr_metrics(pred,T),**integrals(y,tau,pred,T),
                  work=tr(power),positive=tr(np.maximum(power,0)),negative=tr(np.minimum(power,0)),
                  power_min=power.min(),power_max=power.max(),**{'d'+k:v0 for k,v0 in de.items()})
                diss=tr(((comp['D']+comp['SD'])*dy).sum(1))
                output.update(dissipation=diss,balance=tr(power)-diss-sum(de.values()))
                if sign==1:
                    err=tau-tau_phys
                    output.update(tau_RMS=m.rms(err),tau_peak=abs(err).max(),
                         perp_RMS=m.rms(m.tangent(y,W)-tau.sum(1)/m.L),radial_RMS=m.rms(m.radial(y,W)-m.radial(y,pred)),
                         vecF_RMS=m.rms(norm(W[:,:3]-pred[:,:3])),vecM_RMS=m.rms(norm(W[:,3:]-pred[:,3:])),
                         scalarF_RMS=m.rms(norm(W[:,:3])-norm(pred[:,:3])),scalarM_RMS=m.rms(norm(W[:,3:])-norm(pred[:,3:])))
                    assert output['tau_peak']<1e-8
                else:
                    diff=pred[::-1]-raw[tag+'_pred']
                    dtau=tau[::-1]-raw[tag+'_tau']
                    matched.append(dict(original=tag,deltaF=tr(norm(pred[:,:3])-norm(raw[tag+'_pred'][:,0:3]))/T,
                      deltaM=tr(norm(pred[:,3:])-norm(raw[tag+'_pred'][:,3:]))/T,
                      delta_vecF_rms=m.rms(norm(diff[:,:3])),delta_vecM_rms=m.rms(norm(diff[:,3:])),
                      tau_h_RMS=m.rms(dtau[:,0]),tau_k_RMS=m.rms(dtau[:,1]),delta_perp=tr(dtau.sum(1)/m.L)/T))
                M.append(output)
                raw[label+'_tau']=tau;raw[label+'_pred']=pred;raw[label+'_power']=power
                raw[label+'_terms']=np.stack(list(comp.values()),axis=1)
                # Exact Shapley over nonzero terms, deterministic subset expectations.
                keys=[k for k,val in comp.items() if np.any(val)]
                N=len(keys)
                cache={}
                for size in range(N+1):
                    for block in combinations(keys,size):
                        w0=m.allocate(y,sum((comp[k] for k in block),start=np.zeros_like(tau)))
                        cache[frozenset(block)]=np.array([tr(norm(w0[:,:3])),tr(norm(w0[:,3:]))])
                total=np.zeros(2)
                for key,value in comp.items():
                    value2=np.zeros(2)
                    if key in keys:
                        for block,sc in cache.items():
                            if key not in block:
                                value2+=(cache[block|{key}]-sc)/N/math.comb(N-1,len(block))
                    total+=value2
                    part.append(dict(path=label,term=key,work=tr((value*dy).sum(1)),hip_work=tr(value[:,0]*dy[:,0]),knee_work=tr(value[:,1]*dy[:,1]),
                        perp_mean=tr(value.sum(1)/m.L)/T,shapley_F=value2[0]/T,shapley_M=value2[1]/T,
                        abs_tau_h_mean=tr(abs(value[:,0]))/T,abs_tau_k_mean=tr(abs(value[:,1]))/T))
                assert np.allclose(total,[output['JF'],output['JM']],atol=1e-9)
    save('stability',rr);save('baseline',full);save('dynamics',M);save('terms',part);save('velocity_flip',matched)
    np.savez('data/inverse.npz',**raw)
    data={o['path']:o for o in M}
    for label in ['Favg','Mavg','ft','JF','JM']:
        O,R,Or,Rr=[data[k][label] for k in ('OUT','RET','OUT_rev','RET_rev')]
        direction=.5*(O-Or+Rr-R);route=.5*(O-Rr+Or-R)
        measured=full[0][label]-full[2][label]
        print(label,measured,direction,route,measured-direction-route)
        yield dict(metric=label,observed=measured,model=O-R,direction=direction,route_and_clock=route,
            unmodeled=measured-(O-R),direction_on_OUT=O-Or,direction_on_RET=Rr-R,route_forward=O-Rr,route_back=Or-R)
if __name__=='__main__':save('factorial',list(analyze()))
