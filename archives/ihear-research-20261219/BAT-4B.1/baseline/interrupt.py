"""Settling interruption. Apply a finite external wrench on real simulated bodies, never edit state."""
from phased import *
import boot
class Perturb:
    def __init__(self,kind):
        self.kind=kind
        self.t0=None;self.rows=[];self.phys=[];self.rejected=False
    def observe(self,x):
        w=x['runtime']['wall_session']
        since=x['settle_since_s'];t=x['now_s']
        ok=rt.at_goal(x['spec'],x['state'][:2],x['state'][2:],x['start_q'])
        ready=x['phase']=='SETTLING' and x['active_segment'] is None and x['pending'] is None
        if ready and since is not None and t-since>=.015-1e-10 and ok and self.t0 is None:self.t0=w.steps
        if self.t0 is not None or ready:
            self.rows.append(dict(step=w.steps,phase=x['phase'],ready=ready,at_goal=ok,
                dwell=0 if since is None else t-since,q1=x['state'][0],q2=x['state'][1],
                v1=x['state'][2],v2=x['state'][3],owner=w.active_receipt_index))
        if ready and not ok and self.t0 is not None:self.rejected=True
    def recovery(self):
        fn=rt._run_dev_a_active_recovery
        s=textwrap.dedent(inspect.getsource(fn))
        t='        if phase == "SETTLING" and active_segment is None and pending is None:'
        assert s.count(t)==1
        ns=dict(fn.__globals__,probe_now=self.observe)
        exec(compile('from __future__ import annotations\n'+s.replace(t,'        probe_now(locals())\n'+t),'<recovery observation hook>','exec'),ns)
        return ns[fn.__name__]
    def run(self,m,callback):
        old=W._step if hasattr(W,'_step') else None
        def kick(w):
            p=w.plant
            if self.t0 is None or not 0<=w.steps-self.t0<20:return old(w)
            sgn=-1 if self.kind in ('N7','R1','R2') else 1
            amps={'P7':2.50,'N7':2.50,'P6':2.45}
            amp=amps.get(self.kind,2.35+(1.8 if self.kind[-1]=='2' else 1.)*(w.steps==self.t0+19))
            d=p.data;before=d.xfrc_applied.copy()
            d.xfrc_applied[2,4]+=.75*sgn;d.xfrc_applied[9,4]+=sgn*amp
            try:
                n=w.steps
                old(w)
                self.phys.append(dict(step=n,knee=sgn*.75,link=sgn*amp,owner=w.active_receipt_index,
                        a1=d.qacc[p.human_dof_indices][0],a2=d.qacc[p.human_dof_indices][1],v2=d.qvel[p.human_dof_indices][1]))
            finally:d.xfrc_applied[:]=before
        try:
            with patch.object(W,'_step',kick),shifted(m):
                return start(callback,before=self.recovery())
        finally:
            table('settle.csv',self.rows);table('kick.csv',self.phys)
            store('kick.json',dict(t0=self.t0,case=self.kind,interrupted=self.rejected,steps=len(self.phys)))
            print('perturb',self.kind,self.t0,self.rejected,len(self.phys),self.rows[-1:])
if __name__=='__main__':
    m=int(sys.argv[1]);inj=Perturb(sys.argv[2])
    inj.run(m,lambda loc:verify_prefix(loc,m))
