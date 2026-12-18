"""Apply a finite external moment to the same real simulated bodies as .13.
At the first measured 15 ms dwell only. Never set qpos, qvel, clocks or controls.
"""
from steady import *
from interrupt import Perturb

class Loaded(Early):
    def adapt(self,src,g):
        src=super().adapt(src,g)
        r=(out/'recovery_code.txt').read_text()
        anchor='        if phase == "SETTLING" and active_segment is None and pending is None:'
        r=once(r,anchor,'        client.observe_dwell(locals())\n'+anchor)
        (out/'recovery_code.txt').write_text(r)
        exec(compile('from __future__ import annotations\n'+r,'<measured finite moment>','exec'),g)
        return src
    def boot(self,w,runtime):
        super().boot(w,runtime)
        k=sys.argv[6]
        assert k in ('L0','R0','L1','R1','L2','R2','P6','P7','N7') and self.m in (16,17,18,19,20) and self.mode=='science'
        self.exposure=Perturb(k);self.applied=None;self.finished=None
        self.sign=-1 if k[0] in 'NR' else 1
        self.amp={'P6':2.45,'P7':2.5,'N7':2.5}.get(k,2.35)
        self.extra=(0.,1.,1.8)[int(k[1])] if k[0] in 'LR' else 0.
    def observe_dwell(self,x):
        probe=self.exposure;probe.observe(x)
        if self.w.steps!=probe.t0:return
        assert not self.engine.active and self.applied is None and self.finished is None
        a=self.p.data.xfrc_applied
        self.saved=a.copy()
        a[2,4]+=self.sign*.75;a[9,4]+=self.sign*self.amp
        self.applied=a.copy()
        self.initial_candidate=self.w.active_receipt_index
    def integrate(self,count):
        if self.applied is None or self.w.steps+count!=self.exposure.t0+20:
            return super().integrate(count)
        if count>1:super().integrate(count-1)
        w=self.w
        assert w.steps==self.exposure.t0+19 and not self.engine.active
        v=self.p.data.xfrc_applied
        np.testing.assert_array_equal(self.applied,v)
        v[9,4]+=self.extra*self.sign
        try:
            super().integrate(1)
            self.finished=w.steps
            require(w.steps==self.exposure.t0+20,'EXPOSURE')
        finally:
            v[:]=self.saved;self.applied=None
    def save(self):
        super().save()
        if not hasattr(self,'exposure'):return
        z=self.exposure;n=z.t0
        table('dwell.csv',z.rows)
        rec=[]
        if n is not None:
            for k,r in enumerate(self.rec[n:min(self.w.steps,n+20)]):
                rec.append(dict(step=n+k,knee=self.sign*.75,link=self.sign*(self.amp+(k==19)*self.extra),
                         a1_deg=np.rad2deg(r[29]),a2_deg=np.rad2deg(r[30]),owner=int(r[1]),
                         v2_deg=np.rad2deg(r[28]),gap_mm=r[3]*1e3))
            table('exposure.csv',rec)
        store('exposure.json',dict(t0=n,case=z.kind,end=self.finished,reset=z.rejected,coverage=len(rec),
             predecessor=getattr(self,'initial_candidate',None),entered=self.entered,recovered=getattr(self,'length',None),
             active=self.applied is not None,model_forcing='xfrc_applied:2,4 and 9,4'))
        if self.entered:
            require(self.finished==n+20 and z.rejected and self.length>n+20 and
                  all(r['owner']==self.initial_candidate+int(i>=self.m) for i,r in enumerate(rec)),
                 'INTERRUPT_CAUSALITY')

if __name__=='__main__':run(front=Loaded)
