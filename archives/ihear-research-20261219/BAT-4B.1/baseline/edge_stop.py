"""Denial on the recovery side. Same plant, no TASK owner. Software science only."""
from shared_edge import *
from rescue import brake,Parking,private_servo
import types
class FrontPort:
    # Views of the actual prefix transaction. No token, new slot or acknowledgement.
    def __init__(self,x):self.x=x
    @property
    def unknown(self):return self.x.unconfirmed
    @property
    def item(self):return self.x.buffer
    @property
    def revoked(self):return self.x.pending_refused and bool(self.x.w.runtime.get('stage1g_owner_revoked'))

class External:
    recovery=True
    check_parent=Parking.check_parent
    external_write=Parking.external_write
    external_step=Parking.external_step
    def __init__(self,x,row):
        self.trip=now()
        self.w=w=x.w;self.d=w.runtime;self.actual=p=x.p;self.m=x.m
        self.resources=r=x.resources
        self.physical_id=(p.model._address,p.data._address)
        self.sensor=self.d['measurement_layer']
        self.slot=FrontPort(x);self.bk=Box(live=r.backup[0])
        self.raw_write=p.apply_executable_command
        self.guard=Box(step=w._step);self.loc=dict(clearance=x.clear)
        self.outgoing=[];self.in_hold=False;self.deferred_states=w.steps
        self.external_parent=self.d['command_response_history'].rows[-1]['receipt_index']
        self.signal=dict(cause=row['decision'],ns=self.trip,k=None,s=row['source']*.00025,e=p.data.time,
           model=self.physical_id,before=w.steps,predecessor=w.active_receipt_index,stage_cancelled=True,
           first_veto_ns=row['denied_ns'],stage_ns=row['raw_ns'],task_started=False)
        require(not x.entered and not x.engine.active and x.applied is None and x.finished==x.exposure.t0+20
                and not w.native_states and row['effect']==w.steps and row['parent']==w.active_receipt_index and
                not x.pace and x.e['terminal_pending'] and w.active,'RECOVERY_WITHDRAWAL')
        w.apply=types.MethodType(x.direct,w)
    def go(self):
        w=self.w
        try:Parking.stop(self)
        finally:
            store('external/receipt_span.json',w.applied_commands[self.external_parent:])
        require(not w.active and self.slot.revoked and not self.slot.unknown and not self.slot.item
             and self.external_parent+len(self.outgoing)==w.active_receipt_index and
             w.steps==self.deferred_states+len(w.native_states),'INVALID_WITHDRAWAL')
class Rejected(Driven):
    def park(self,row):
        self.length=self.w.steps
        self.park_started=True
        stop=External(self,row)
        stop.go()
        store('edge_denial.json',dict(status='DENIED_AND_EXTERNAL',reason=row['decision'],
             world_end=self.w.steps,first_denied=self.length,parent=row['parent'],task_issued=False,
             external=stop.status,unknown=self.unconfirmed,added_task_steps=0))
    def run(self,*args):
        super().run(*args)
        require(self.park_started and not self.entered and len(self.w.native_states)==self.w.steps
             and not self.w.active and not self.engine.active,'NO_CLOSED_WORLD')
def prepare_edge(r):
    assert r.mode=='science'
    r.beta=float(sys.argv[7])
    r.brake=brake.build(r.beta)
    r.limits=brake.read(brake.support/'D_HANDOFF.json')['all_limits']
    r.static_load=np.asarray(brake.read(brake.support/'trial.json')['load'])
    assert r.backup[0].command.__globals__['STOP_BETA']==r.beta
    (out/'external').mkdir()
if __name__=='__main__':
    with private_servo(float(sys.argv[7])):
        run(Shared if sys.argv[1]=='20' else Steady,Rejected,prepare_edge)
