"""Observe physical commit and command service times, enforce a finite 200-step review."""
from time import monotonic_ns as ns
from functools import wraps
import mujoco, numpy as np
from scientific_guard import ScientificGuard
from profiling import data
from hashlib import sha256

def initial(plant):
    code=mujoco.mjtState.mjSTATE_INTEGRATION
    state=np.empty(mujoco.mj_stateSize(plant.model,code))
    mujoco.mj_getState(plant.model,plant.data,state,code)
    return state,sha256(state.tobytes()).hexdigest()

class Gate(ScientificGuard):
    def __init__(self,loc,tx):
        super().__init__(loc,tx)
        self.lease=None
        self.timings=[]
        self.notices=[]
        self.start_times=[]
        self.writer_actual=self.writer
        self.writer=self.stamp
        self.original_tick=self.wall.next_control_tick
        self.wall.next_control_tick=self.integrate
        allocator=self.runtime['allocator']
        for key in ('allocate','allocate_wrenches_batch'):
            if hasattr(allocator,key):
                setattr(allocator,key,self.timed(getattr(allocator,key),key))
        from traction_mpc_stage5 import human_waypoint_shadow as hw
        hw.filter_stage5_executable_action_with_pose=self.timed(hw.filter_stage5_executable_action_with_pose,'filter')
        self.runtime['observer'].update=self.timed(self.runtime['observer'].update,'observer')
    def timed(self,fn,key):
        @wraps(fn)
        def measure(*args,**kwargs):
            start=ns()
            try:
                result=fn(*args,**kwargs)
                if key=='filter':self.t['filter_status']=str(result.status)
                return result
            finally:self.t[key]=self.t.get(key,0)+(ns()-start)*1e-6
        return measure
    def begin(self):
        self.t=dict(start_ns=ns(),step=self.wall.steps,epoch=self.plant.data.time)
        self.timings.append(self.t)
    def stamp(self,command):
        t=self.t
        t['write_start_ns']=ns()
        self.writer_actual(command)
        t['written_ns']=ns()
    def integrate(self):
        t=self.t
        t['commit_ns']=ns()
        t['receipt']=self.wall.active_receipt_index
        t['to_commit_ms']=(t['commit_ns']-t['start_ns'])*1e-6
        t['fast_ms']=t['to_commit_ms']-t.get('review_ms',0.)
        if 'take_ns' in t:t['take_to_commit_ms']=(t['commit_ns']-t['take_ns'])*1e-6
        r=self.wall.applied_commands[t['receipt']]
        ack=self.tx.journal[-1]
        if ack['receipt_object'] is not r: self.fail('NATIVE_RECEIPT_ALIAS')
        if ack['request'] is not None:
            if self.proposal['request_id']!=ack['request']: self.fail('REQUEST_BINDING')
            self.lease=self.proposal
            self.lease['first_step']=self.wall.steps
            self.lease['exclusive_step']=self.wall.steps+200
            self.lease['committed_ns']=t['commit_ns']
        l=self.lease
        if l is None or l['digest']!=ack['digest'] or l['phase']!=self.runtime['stage1g_phase'].value:
            self.fail('UNOWNED_INTERVAL')
        r.update(bat_review=l['request_id'],bat_origin=l['origin'],bat_origin_digest=l['origin_digest'],
                 bat_origin_host_ns=l['origin_host_ns'],bat_age=t['epoch']-l['origin'],
                 bat_step=self.wall.steps,bat_written_ns=t['written_ns'],bat_committed_ns=t['commit_ns'])
        try:return self.original_tick()
        finally:t['native_interval_ms']=(ns()-t['commit_ns'])*1e-6
    def checked_step(self):
        if self.lease is None or not self.lease['first_step']<=self.wall.steps<self.lease['exclusive_step']:
            self.fail('BAT_INTERVAL_EXPIRED')
        super().checked_step()
