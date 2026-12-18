"""Extend the existing instantaneous prewrite test to the recovery-side boundary.
The original Guard is evaluated at the actual end of the applied parent. Its
writer callback only returns the inspected object to the sole C1b actuator.
"""
from sealpoly import *
from disturb import Loaded

class BoundaryCheck:
    def adapt(self,src,g):
        src=super().adapt(src,g)
        self.edge_checks=[]
        r=(out/'recovery_code.txt').read_text()
        t='        if phase == "SETTLING" and active_segment is None and pending is None:'
        r=once(r,t,t+'\n            client.before_handoff(locals())')
        (out/'recovery_code.txt').write_text(r)
        exec(compile('from __future__ import annotations\n'+r,'<stationary interlock>','exec'),g)
        return src
    def before_handoff(self,x):
        if not x['model_activated']:return
        e=self.e
        require(e['s']==self.w.steps,'BOUNDARY_STEP')
        e['terminal_pending']=True
        self.tspec=x['spec'];self.conf=x['config'];self.clear=x['clearance']
        self.dwell=x['settle_since_s']
    def entry_interlock(self,w,c,prev):
        # Keep all original current Guard predicates, never treat a numeric
        # preview as TRACK or terminate a task clock here.
        e=self.e
        require(e['stage']=='ACTIVE_RECOVERY' and prev is w.runtime['last_command'] and
             self.buffer[0] is c and w.applied_commands[w.active_receipt_index]['native_steps']==20 and
             w.steps==e['s']+self.m and not self.engine.active,'HANDOFF_NO_PARENT')
        if self.pace:until(e['deadline'])
        d=w.runtime
        g=P.ScientificGuard.__new__(P.ScientificGuard)
        g.wall=w;g.plant=self.p;g.spec=self.tspec;g.env=self.clear.envelope;g.config=self.conf
        g.rom=np.array(g.spec.q_bounds_rad).copy()
        g.rom[:,0]=np.maximum(g.rom[:,0],d['model'].q_min_rad)
        g.rom[:,1]=np.minimum(g.rom[:,1],d['model'].q_max_rad)
        g.runtime=dict(d,monitor=w.veto.monitor)
        g.tx=Box(revoked=bool(d.get('stage1g_owner_revoked')))
        g.failure=None;g.fast=[]
        def checked(obj):
            require(obj is c and not g.tx.revoked,'EDGE_DENIED')
        g.writer=checked
        row=dict(source=e['s'],effect=w.steps,parent=w.active_receipt_index,
                 raw_ns=e['available_ns'],parent_end=e['parent_end'],read_ns=now(),
                 at_s=self.p.data.time,previous_dwell_start=self.dwell)
        self.edge_checks.append(row)
        try:
            self.read_veto(w.veto,w,prev)
            t=w.veto.last
            e['veto_ns']=now()
            o,it,m,z=t
            g.current=o,it,m
            require(z.fast_motion_valid and z.human_motion_valid and not d['authority'].evaluate(z).violation,
                    'EDGE_AUTHORITY')
            row.update(fast=z.fast_motion_acceleration_rad_s2,slow=z.human_motion_acceleration_rad_s2,
                     sensor_s=o.sample_timestamp_s,available_ns=e['veto_ns'])
            g.write(c)
            row.update(decision='ELIGIBLE',allowed_ns=now())
        except BaseException as exc:
            row.update(decision=g.failure or str(exc),denied_ns=now())
            self.buffer=None;self.pending_refused=True
            d['stage1g_owner_revoked']=row['decision']
            if g.failure and hasattr(self,'park'):
                self.park(row)
            w.active=False
            if g.failure:raise Miss(g.failure) from exc
            raise
        finally:
            if g.fast:
                # Local Guard callback proves only the numerical checks passed.
                # Only the separately recorded ACK and native ID count as actuation.
                metrics=dict(g.fast[-1]);metrics.pop('written',None)
                row['check']=metrics
    def save(self):
        if getattr(self,'pending_refused',False) and not getattr(self,'park_started',False):
            w=self.w
            r=w.applied_commands[w.active_receipt_index]
            require(not self.entered and w.active_receipt_index==len(w.applied_commands)-1
                and r['native_steps']==20 and w.steps==r['effect_step']+20 and not self.unconfirmed and
                np.array_equal(r['command_torque_nm'],self.p.data.ctrl[self.p.actuator_ids]),'ILLEGAL_PROMOTION')
            store('edge_denial.json',dict(status='DENIED',world_end=w.steps,parent=w.active_receipt_index,
                reason=w.runtime['stage1g_owner_revoked'],task_issued=False,unknown=self.unconfirmed,added_steps=0))
        if getattr(self,'edge_checks',None):
            for row in self.edge_checks:
                stage=next(e for e in self.events if e['s']==row['source'])
                row.update(confirmed=stage.get('ack_ns'),installed=stage.get('installed_ns'),
                     steps_consumed=(self.w.applied_commands[row['parent']+1]['native_steps'] if stage.get('ack_ns') else 0))
                require(not row['confirmed'] or row['decision']=='ELIGIBLE' and
                     row['allowed_ns']<=row['installed']<=row['confirmed'],'EDGE_HISTORY')
            store('edge_checks.json',self.edge_checks)
        super().save()
class Edge(BoundaryCheck,Early):pass
class Driven(BoundaryCheck,Loaded):pass
def test(cls=Steady,first=Edge,probe=Driven,setup=None):
    front=probe if 'exposure' in sys.argv else first
    if 'polynomial' in sys.argv:poly(cls,front,setup)
    else:run(cls,front,setup)
if __name__=='__main__':test()
