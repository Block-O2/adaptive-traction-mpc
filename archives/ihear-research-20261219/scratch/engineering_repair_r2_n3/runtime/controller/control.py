"""Live, causal one-layer independent jerk MPC. No snapshot action pool."""
from time import perf_counter
from types import SimpleNamespace as NS
from itertools import product
import numpy as np
from scipy.optimize import minimize
from force import wrench_batch
from reference import build,qualified,certify_forecast
from traction_mpc_stage5.human_waypoint_shadow import TRACKING_KP_RAD_S2_PER_RAD as KP, TRACKING_KD_RAD_S2_PER_RAD_S as KD
from traction_mpc_stage5.full3d_adaptive_integration_v1 import runtime as rt
from phase_coordinates import Phase
from coupled_witness import make_witness
from optimizer_repair import unchecked_plan
from terminal_witness import wrap,select_robust_terminal_reference,in_original_terminal_box
from period44 import H, DT, FEEDBACK_TICKS
TAU=.025754191413089225
u,w=np.polynomial.legendre.leggauss(5)
u=(u+1)/2
w=w/2
ticks=np.arange(FEEDBACK_TICKS)*DT

def feasible_range(q,v,a,V,A,rom):
    # z=j*H/A. Exact semi-infinite velocity bounds reduce to endpoints
    # and a stationary point of 2H*(bound-v-a*t)/(A*t*t).
    lo=(-A-a)/A
    hi=(A-a)/A
    for bound,lower in [(0*v,True),(V,False)]:
        with np.errstate(invalid='ignore',divide='ignore'):
            critical=2*(bound-v)/a
        times=np.array([H+0*v,np.where((critical>0)&(critical<H),critical,H)])
        z=2*H*(bound-v-a*times)/(A*times**2)
        if lower:lo=np.maximum(lo,z.max(axis=0))
        else:hi=np.minimum(hi,z.min(axis=0))
    base=q+v*H+a*H**2/2
    lo=np.maximum(lo,6*(rom[:,0]-base)/(A*H**2))
    hi=np.minimum(hi,6*(rom[:,1]-base)/(A*H**2))
    return lo,hi

def jets(x,j,t):
    t=np.array(t)[None,:,None];j=j[:,None,:]
    return (x.q_rad+x.dq_rad_s*t+x.ddq_rad_s2*t**2/2+j*t**3/6,
            x.dq_rad_s+x.ddq_rad_s2*t+j*t**2/2,x.ddq_rad_s2+j*t)

def force(model,observed,wrench,residual,xyz,kind):
    q,v,a=xyz
    if kind=='M0':
        pred=wrench_batch(model,*[y.reshape(-1,2) for y in xyz])+residual
        return np.linalg.norm(pred[:,:3],axis=-1).reshape(-1,5)@w
    oq,ov,oa=observed
    t=ticks[:,None]
    qh=oq+ov*t+oa*t*t/2
    vh=ov+oa*t
    pd=KP*(q-qh)+KD*(v-vh)
    eff=oa+pd-pd[:,:1]
    drive=(wrench_batch(model,np.broadcast_to(qh,eff.shape).reshape(-1,2),np.broadcast_to(vh,eff.shape).reshape(-1,2),eff.reshape(-1,2))+residual).reshape(-1,FEEDBACK_TICKS,6)
    start=wrench
    fractions=np.exp(-u*DT/TAU)[None,:,None]
    means=[]
    for d in drive.transpose(1,0,2):
        path=d[:,None,:]+(start-d)[:,None,:]*fractions
        means.append(np.linalg.norm(path[:,:,:3],axis=-1)@w)
        start=d+(start-d)*np.exp(-DT/TAU)
    return np.mean(means,axis=0)

class Policy:
    def __init__(self,arm,weights,seeds,adaptive_endpoint=False):
        self.arm=arm;self.weights=weights;self.seeds=seeds
        self.adaptive_endpoint=adaptive_endpoint
        self.return_grid=None
        self.phase=None;self.latch=False;self.record=[]
    def endpoint(self,kw,x):
        if not self.adaptive_endpoint or kw['task_phase'].value!='RETURN':return None
        sch=kw['scheduler'];phase=kw['phase'];goal=phase.goal
        if self.return_grid is None:
            selection=select_robust_terminal_reference(spec=sch.spec,goal=goal,clearance=sch.clearance_evaluator,origin=phase.start)
            points=np.array(selection['endpoint_candidates'])
            radii=selection['endpoint_error_ball_rad']
            ranked=sorted(range(len(points)),key=lambda i:(-radii[i],np.sum((points[i]-goal)**2),i))
            self.return_grid=np.array([points[i] for i in ranked if radii[i]>=0 and np.all(phase.sign*(points[i]-goal)<=0) and in_original_terminal_box(sch.spec,points[i],goal)])
        for q in self.return_grid:
            if np.all(phase.sign*(q-x.q_rad)>=-1e-12) and sch.clearance_evaluator.evaluate(q+kw['offset'])>=0:
                return q
        return None
    def entry(self,kw):
        d=self.seeds[kw['task_phase'].value]
        selected=d['selected'] or d['feasible_seed_repair']
        phase=kw['phase']
        target=Phase(phase.start,d['terminal_endpoint_family']['endpoint_rad']) if selected['family'].startswith('terminal_set_') else phase
        if selected['family'].endswith('independent'):
            plan=unchecked_plan(kw['initial'],np.array(selected['u']),.1,target,kw['limits'])
        else:plan=make_witness(kw['initial'],np.array(selected['u']),.1,target,kw['limits'],checked=False)
        return wrap(plan,phase,kw['task_phase'],target)
    def __call__(self,*,x,observed,wrench,**kw):
        start=perf_counter()
        epoch=kw['epoch_s'];phase=kw['task_phase'].value
        sch=kw['scheduler'];b=kw['belief'];lim=kw['limits'];off=kw['offset'];elapsed=kw['phase_elapsed_s']
        inc=kw['incumbent']
        if inc is None:inc=self.entry(kw)
        sign=kw['phase'].sign
        S=np.abs(np.array(sch.spec.outbound_goal_target_rad)-sch.spec.start_return_target_rad)
        tol=np.array(sch.spec.joint_angle_completion_tolerance_rad)
        remaining=np.mean(np.maximum(abs(observed[0]-kw['phase'].goal)-tol,0)/S)
        quantum=np.mean(tol/S)
        # Accumulate missed work across replans. Only a feasible current witness
        # can provide a new pace observation. Neither the phase clock nor the resource clock changes.
        if self.phase!=phase:
            self.debt=0.
            self.witness_rate=0.
        else:
            self.debt=max(0., self.debt+self.witness_rate*(epoch-self.previous_epoch)-(self.previous_remaining-remaining))
        self.previous_epoch=epoch
        self.previous_remaining=remaining
        usable=kw['incumbent'] is not None and not kw.get('replace_invalid_incumbent',False)
        self.witness_rate=remaining/max(H,inc.duration_s) if usable else 0.
        if self.phase!=phase:
            self.phase=phase;self.latch=False;self.mark=remaining;self.check=epoch+inc.duration_s
        elif not self.latch:
            if self.mark-remaining>=quantum:
                self.mark=remaining;self.check=epoch+inc.duration_s
            elif epoch>=self.check:
                self.latch=True
        # Once stalled, run the legal witness to phase completion. Never restart its clock.
        row=dict(epoch=epoch,phase=phase,remaining=remaining,mark=self.mark,check=self.check,latch=self.latch,
                 rejected=[],baseline_feasible=not kw.get('replace_invalid_incumbent',False))
        row.update(progress_debt=self.debt,witness_rate=self.witness_rate,debt_active=bool(usable and self.debt>=quantum))
        self.record.append(row)
        def seal(s,mode,meta=None):
            log={}
            if mode=='MPC':certify_forecast(s,H,sch,b,off)
            cov=qualified(s,sch,b,off,elapsed,epoch,log)
            row.update(mode=mode,digest=s.digest,events=len(cov.events),duration=s.duration_s,normal_ms=log['normal_ms'],stop_ms=log['stop_ms'],planning_ms=(perf_counter()-start)*1000)
            if meta:row.update(meta)
            return s,cov,dict(selected=row.get('j'),certificate={'feasible':True},**row)
        if self.latch or self.arm=='W':
            return seal(inc,'RECOVERY_LATCH' if self.latch else 'WITNESS')
        V,A=lim.velocity,lim.acceleration
        rom=np.array(sch.spec.q_bounds_rad)
        rom=np.c_[np.maximum(rom[:,0],lim.rom[:,0]),np.minimum(rom[:,1],lim.rom[:,1])]
        rom=np.c_[np.maximum(rom[:,0],rom[:,0]-off),np.minimum(rom[:,1],rom[:,1]-off)]
        lo,hi=feasible_range(sign*x.q_rad,sign*x.dq_rad_s,sign*x.ddq_rad_s2,V,A,np.sort(rom*sign[:,None],axis=1))
        row.update(lo=lo.tolist(),hi=hi.tolist())
        if np.all(lo<=hi):
            endpoint=self.endpoint(kw,x)
            row['witness_endpoint']=None if endpoint is None else endpoint.tolist()
            model=b.human_model()
            kind='M0' if self.arm=='M0' else 'M2'
            def score(z):
                z=np.atleast_2d(z);j=z*sign*A/H
                pred=force(model,observed,wrench,kw['residual'],jets(x,j,u*H if kind=='M0' else ticks),kind)
                a0=x.ddq_rad_s2/A
                dz=z*sign
                ra=np.mean(a0*a0+a0*dz+dz*dz/3,axis=1)
                rj=np.mean(z*z,axis=1)
                dq=H*(x.dq_rad_s+H*(x.ddq_rad_s2/2+j*H/6))
                progress=np.mean(sign*dq/S,axis=1)/H/.26828
                la,lj,lv=self.weights
                cost=la*ra+lj*rj-lv*progress
                if self.arm!='C2':cost=cost+pred/200
                return cost,pred,ra,rj,progress
            grid=np.array(list(product(*[np.unique(np.r_[np.linspace(l,h,5),np.clip(0,l,h)]) for l,h in zip(lo,hi)])))
            seed=grid[np.argmin(score(grid)[0])]
            opt=minimize(lambda z:score(z)[0][0],seed,method='L-BFGS-B',bounds=list(zip(lo,hi)),options={'ftol':1e-13,'gtol':1e-9,'maxiter':18})
            candidates=np.unique(np.vstack([grid,np.clip(opt.x,lo,hi)]),axis=0)
            costs,pred,ra,rj,prog=score(candidates)
            order=np.argsort(costs,kind='stable')
            if row['debt_active']:
                # Preserve the complete candidate domain and force ordering among actions that repay the witness pace.
                deficit=np.maximum(self.witness_rate-prog*.26828,0.)
                order=np.lexsort((costs,deficit))
            row.update(pool=len(order),range_N=float(np.ptp(pred)),solver=bool(opt.success))
            for i in order:
                j=candidates[i]*sign*A/H
                for fam in (('common','independent') if phase=='OUTBOUND' else ('independent','common')):
                    try:
                        s=build(x,j,inc,lim,family=fam,endpoint=endpoint)
                        return seal(s,'MPC',dict(j=j.tolist(),pred=float(pred[i]),rank=int(np.where(order==i)[0][0]),ra=ra[i],rj=rj[i],progress=prog[i],family=fam,model=kind))
                    except (ValueError,RuntimeError,ArithmeticError) as err:
                        row['rejected'].append([int(i),fam,str(err)[:120]])
        return seal(inc,'CARRY')
