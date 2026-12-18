"""Reference progress from actual native-step count, with honest source clocks.

MuJoCo's repeated time+=dt accumulates binary64 error. Actual integrated steps
give the scheduled nominal elapsed time exactly; source/sample/phase/resource
timestamps remain their original physical clock values.
"""
from fractions import Fraction as F
from traction_mpc_stage5.full3d_adaptive_integration_v1.online_reference import OnlineReferenceOwner
class NativeReferenceOwner(OnlineReferenceOwner):
    def __init__(self,initial,*,runtime,epoch_s):
        super().__init__(initial,epoch_s=epoch_s);self.runtime=runtime;self.epoch_steps=self.step_index();self.step_segments=[]
    def step_index(self):
        wall=self.runtime['wall_session']
        if self.runtime.get('stage1g_evidence')=='SYNTHETIC_CLOCK_REPLAY_ZERO_PHYSICS':return int(self.runtime.get('stage1g_synthetic_control_tick',0))*wall.sensor_steps
        return wall.steps
    def elapsed(self,now):
        if now!=float(self.runtime['plant'].data.time):raise ValueError('REFERENCE_QUERY_REQUIRES_CURRENT_NATIVE_EVENT')
        start=self.step_segments[-1][0] if self.step_segments else self.epoch_steps
        steps=self.step_index()-start
        elapsed=float(F(steps)*F(float(self.runtime['wall_session'].dt)))
        # Prepared native-grid stops carry their construction's integer step
        # count. This avoids comparing two differently rounded sums at the
        # SAME registered control event; no sensor/phase time is rewritten.
        if self.schedule is not None and self.schedule.endpoint_native_steps is not None and steps>=self.schedule.endpoint_native_steps:
            elapsed=max(elapsed,self.schedule.duration_s)
        return elapsed
    def install(self,s,epoch,key):
        if epoch!=float(self.runtime['plant'].data.time):raise ValueError('REFERENCE_INSTALL_EPOCH_MISMATCH')
        self.schedule=s;self.schedule_epoch_s=epoch;self.owned_segments.append((epoch,s));self.model_key=key;self.step_segments.append((self.step_index(),s))
    def sample(self,t):
        if self.schedule is None:return super().sample(t)
        return self.schedule.sample(self.elapsed(t))
