"""Supplement after original test. Additional veto only. No change to frozen L6."""
from types import SimpleNamespace
from identifier import Identifier,now
from integral import samples
from mechanics import H0,B0
from integral import KEEP
from qp import drift_test
import numpy as np

class TranslationCheck(Identifier):
    def nominate(self,m):
        super().nominate(m)
        if not self.pending:return
        t=now()
        o=self.hist.observations[:self.hist.last+1]
        z=o[8::2]
        p=z[:,:2]-H0[3]*z[:,2:4]/np.linalg.norm(z[:,2:4],axis=1)[:,None]
        g=H0.copy()
        for _ in range(3):
            d=p-g[:2]
            r=np.linalg.norm(d,axis=1)
            J=d/r[:,None]
            shift=np.linalg.solve(J.T@J+len(z)*.02**2*np.eye(2),J.T@(r-H0[2])-
                                  len(z)*.02**2*(g[:2]-H0[:2]))
            g[:2]=H0[:2]+np.clip(g[:2]+shift-H0[:2],-.005,.005)
        circle=np.sqrt(np.mean((np.linalg.norm(p-g[:2],axis=1)-g[2])**2))
        rms=np.inf
        if circle<.00020:
            # Fixed lengths + prior dynamics. Recompute offset null model only
            # from arrived observations, never use these parameters for control.
            data=SimpleNamespace(cache=samples(o,g),last=self.hist.last,begin=self.hist.begin,H=g)
            rms=drift_test(data,B0[KEEP])
        self.translation=(circle,rms)
        self.elapsed('translation_check',t)

    def assess(self,pending):
        e=super().assess(pending)
        e['translated_circle'],e['translated_rms']=self.translation
        if e['reason']=='accept' and e['translated_rms']<.095:e['reason']='translation'
        return e
