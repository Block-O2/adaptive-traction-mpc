import copy
import numpy as np
from native_moving_transaction import MovingTransaction
from native_integration import model_key
from light_packet import Denied,mechanics,DT
from profiling import meter
from traction_mpc_stage5.task import TaskPhase

class LocalTx(MovingTransaction):
    @staticmethod
    def jet_same(a,b):
        return max(np.max(abs(getattr(a,k)-getattr(b,k))) for k in ('q_rad','dq_rad_s','ddq_rad_s2'))<=1e-10
    def write(self,s,p,req,kw,observed_a,valid,elapsed,*,normal=False):
        with meter('actual_admission'):
            x,state,offset=self._context(s,kw['epoch'],kw['observation'],kw['measurement'],kw['phase'],kw['expected_key'])
            if p.key!=kw['expected_key']:raise Denied('packet_model_mismatch')
            if p.normal is not s or p.source != kw['measurement'].sample_time_s:raise Denied('packet_source_or_schedule_mismatch')
            if not self.jet_same(s.sample(0),x):raise Denied('C2')
            if not valid or not np.all(np.isfinite(observed_a)):raise Denied('actual_acceleration_unavailable')
            if normal:
                if not 0<=kw['epoch']-p.source<.100-1e-12:raise Denied('expired_source')
                sch=self.scheduler;V=np.asarray(sch.spec.task_joint_velocity_limit_rad_s);A=np.asarray(sch.spec.task_joint_acceleration_limit_rad_s2)
                if not (np.all(abs(state[2:]-x.dq_rad_s)+V*sch.reference_velocity_fraction<=V) and np.all(abs(observed_a-x.ddq_rad_s2)+A*sch.reference_acceleration_fraction<=A)):raise Denied('tracking_reserve')
            v=dict(feasible=True,normal_deadline_applies=kw['phase'] is TaskPhase.HOLD,phase_deadline_physics_s=kw['epoch']+self.scheduler.spec.phase_timeout_s-elapsed,schedule_duration_s=s.duration_s)
        result,receipt=self._execute(s,kw['epoch'],kw['observation'],kw['interface'],kw['measurement'],req,v,p.key,p)
        self.activation_identity=(self.runtime['wall_session'].epoch_ns,receipt['receipt_index'],self.owner.step_segments[-1][0],s.digest,kw['phase'].value,p.key)
        return result,receipt
    def follow(self,kw,p):
        with meter('actual_admission'):
            _,_,offset=self._context(self.owner.schedule,kw['epoch'],kw['observation'],kw['measurement'],kw['phase'],p.key)
            if p.key!=kw['expected_key'] or self.owner.model_key!=p.key or p.normal is not self.owner.schedule or not 0 <= kw['epoch']-p.source < .100-1e-12:raise Denied('stale_or_unowned_packet')
        return self._execute(self.owner.schedule,kw['epoch'],kw['observation'],kw['interface'],kw['measurement'],None,None,p.key,p,ownership=False)

