"""Finite TASK30s resource contract with installed certified stop ownership."""
from dataclasses import dataclass,field
import numpy as np
@dataclass
class ResourceExecution:
    start_s:float
    limit_s:float=30.
    mode:str='RUNNING'
    stop_epoch_s:float|None=None
    stop_duration_s:float|None=None
    stop_digest:str|None=None
    events:list=field(default_factory=list)
    def decide(self,now,coverage,*,request_stop=False,reason='RESOURCE_RESERVE'):
        elapsed=now-self.start_s
        if self.mode!='RUNNING':return self.mode
        current=coverage.at(0.);future=coverage.at(.005)
        if elapsed+current.reserve_s>self.limit_s+1e-10:raise RuntimeError('RESOURCE_STOP_NOT_ADMISSIBLE_BEFORE_WRITE')
        if request_stop or elapsed+.005+future.reserve_s>self.limit_s+1e-10:
            self.events.append(dict(event='STOP_REQUESTED',reason=reason,elapsed_s=elapsed,reserve_s=current.reserve_s,stop_duration_s=current.schedule.duration_s,known_interface_s=.005,host_WCET_claim=False))
            return 'START_STOP'
        return 'CONTINUE'
    def applied(self,now,event,receipt):
        if self.mode!='RUNNING' or not receipt.get('applied') or receipt.get('supervisor_mode')!='TRACK':raise RuntimeError('RESOURCE_STOP_WRITE_NOT_COMMITTED')
        self.mode='STOPPING';self.stop_epoch_s=now;self.stop_duration_s=event.schedule.duration_s;self.stop_digest=event.schedule.digest
        self.events.append(dict(event='STOP_WRITE_COMMITTED',epoch_s=now,receipt=receipt['receipt_index']))
    def finished(self,now,owner,receipt):
        if self.mode!='STOPPING':return False
        if now-self.stop_epoch_s<self.stop_duration_s+.005-1e-10:return False
        q=owner.sample(now)
        if np.any(q.dq_rad_s!=0) or np.any(q.ddq_rad_s2!=0):raise RuntimeError('RESOURCE_REFERENCE_NOT_STOPPED')
        endpoint=owner.schedule.sample(owner.schedule.duration_s)
        if owner.schedule.digest!=self.stop_digest or owner.schedule_epoch_s!=self.stop_epoch_s:raise RuntimeError('RESOURCE_STOP_OWNER_CHANGED')
        if (not receipt.get('applied') or receipt.get('supervisor_mode')!='TRACK' or receipt.get('native_steps',0)!=20
            or receipt.get('stage1g_reference_schedule_digest')!=self.stop_digest or receipt.get('stage1g_reference_schedule_epoch_s')!=self.stop_epoch_s
            or not np.array_equal(receipt.get('q_ref_rad'),endpoint.q_rad) or not np.array_equal(receipt.get('dq_ref_rad_s'),endpoint.dq_rad_s)
            or not np.array_equal(receipt.get('stage1g_reference_acceleration_rad_s2'),endpoint.ddq_rad_s2)):raise RuntimeError('RESOURCE_ENDPOINT_NOT_EXECUTED')
        if now-self.start_s>self.limit_s+1e-10:raise RuntimeError('RESOURCE_STOP_OVERRUN')
        self.mode='REFERENCE_STOP_EXECUTED'
        self.events.append(dict(event=self.mode,task_elapsed_s=now-self.start_s,endpoint_receipt=receipt['receipt_index'],endpoint_native_steps=receipt['native_steps'],claim='controlled reference bridge/stop and zero-velocity endpoint command executed; actual Human state reported separately'))
        return True
