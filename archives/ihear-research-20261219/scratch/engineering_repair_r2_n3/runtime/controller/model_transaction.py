"""Scientific single-owner model offers at 20 ms; commit only at a native normal handoff."""
import copy,time
import numpy as np
from reference import qualified,certify_forecast
from native_integration import model_key
from traction_mpc_stage5.full3d_adaptive_integration_v1 import runtime as rt
class Offers:
    def __init__(self,epoch):
        self.previous=None
        self.next=epoch+rt.ADAPTATION_DT_S
        self.offer=None
        self.records=[]
    def observe(self,loc,obs,interface,model):
        now=float(obs.sample_timestamp_s)
        if now+1e-12<self.next:return
        if self.offer is not None:
            self.records[-1]['outcome']='SUPERSEDED_WITHOUT_NORMAL_HANDOFF'
            self.offer=None
        st=obs.as_array()
        torque=rt.measured_transmitted_human_input(obs,interface,model)
        if self.previous is not None:
            then,x,u=self.previous
            tic=time.perf_counter()
            trial=copy.deepcopy(loc['updater'])
            diag=trial.observe_dynamics(q_rad=x[:2],dq_rad_s=x[2:],ddq_rad_s2=(st[2:]-x[2:])/(now-then),applied_generalized_torque_nm=u)
            rec=dict(source=now,old=loc['updater'].sequence,new=trial.sequence,diagnostics=diag,
                     outcome='OFFERED' if diag['accepted_for_belief'] else 'IDENTIFIER_REJECTED',fit_ms=(time.perf_counter()-tic)*1000)
            self.records.append(rec)
            if diag['accepted_for_belief']:self.offer=trial
        self.previous=(now,st.copy(),torque.copy());self.next=now+rt.ADAPTATION_DT_S
    def prepare(self,tx,proposal,current,measurement,obs,oldkey,elapsed,epoch,resource):
        trial=self.offer
        if trial is None:return None
        self.offer=None
        rec=self.records[-1]
        tic=time.perf_counter()
        try:
            if rec['source']!=obs.sample_timestamp_s or tx.owner.model_key!=oldkey:
                raise ValueError('OFFER_NOT_CURRENT_OR_OLD_OWNER_MISMATCH')
            if tx.revoked or resource.mode!='RUNNING' or current is None:raise ValueError('OWNER_NOT_AVAILABLE')
            b=trial.snapshot();m=b.human_model();sch=copy.copy(tx.scheduler);sch.human_model=m
            observer=copy.copy(tx.runtime['observer'])
            newobs,interface=observer.update(measurement,m,human_model_version=f'belief_{b.sequence}')
            if not np.array_equal(newobs.as_array(),obs.as_array()):raise ValueError('MONITOR_OBSERVATION_REQUIRES_REINITIALIZATION')
            offset=newobs.as_array()[:2]-tx.owner.sample(epoch).q_rad
            # Both current and new schedules keep independent normal and all 21 stopping events.
            qualified(current,sch,b,offset,elapsed,epoch,{})
            if proposal is not current and len(proposal.plan.pieces)>=2 and proposal.plan.pieces[0].duration==.040 and proposal.plan.pieces[1].duration==.035:
                certify_forecast(proposal,.040,sch,b,offset)
            cov=qualified(proposal,sch,b,offset,elapsed,epoch,{})
            key=model_key(b,sch.clearance_evaluator)
            cov.validate(proposal,key,offset,epoch)
            if copy.deepcopy(resource).decide(epoch,cov)!='CONTINUE':raise ValueError('STOP_RESERVE_TAKES_PRIORITY')
            rec.update(digest=proposal.digest,model_hash=key[1],epoch=epoch,offset=offset.tolist())
            return trial,b,sch,newobs,interface,observer,key,cov
        except (RuntimeError,ValueError,ArithmeticError) as e:
            rec['outcome']='PREPARE_REJECTED:'+str(e)[:240]
            return None
        finally:rec['prepare_ms']=(time.perf_counter()-tic)*1000

