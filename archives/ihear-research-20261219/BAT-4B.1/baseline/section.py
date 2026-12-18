"""Hot call census on active TASK, including all sensors. Not a clock result."""
from prepared import *
from counts import export
import cProfile
class Section(Prepared):
    def __init__(self,loc,r):
        self.entry_ticks=cProfile.Profile()
        self.steady=cProfile.Profile()
        self.entry_ticks.enable()
        super().__init__(loc,r)
    def frame(self,k):
        if k==1:
            self.entry_ticks.disable();self.steady.enable()
        return super().frame(k)
    def audit(self):
        self.steady.disable();self.entry_ticks.disable()
        export('entry',self.entry_ticks);export('steady',self.steady)
        functions=[self.clock.__class__, type(self.w.veto.layer),type(self.w.veto.observer),type(self.w.veto.monitor),
               type(self.d['model']),type(self.guard.env),type(self.d['authority']),
               type(self.d['clearance_feedback']) if 'clearance_feedback' in self.d else None,
               type(self.d['allocator']),type(self.d['contract']),type(self.bk.live),type(self.sensor)]
        import importlib
        u=importlib.import_module(rt._execute_interval.__module__.rsplit('.',1)[0]+'.clearance_feedback')
        for fn in functions+[u]:
            if fn and fn.__module__!='builtins' if inspect.isclass(fn) else fn is not None:
                (out/(fn.__name__+'.txt')).write_text(inspect.getsource(fn))
        return super().audit()
if __name__=='__main__':prepared_trial(Section)
