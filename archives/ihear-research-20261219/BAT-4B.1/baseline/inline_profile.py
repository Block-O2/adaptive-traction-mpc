"""Separated instruction census with updated job and exact snapshot path."""
from inline import *
from jobcost import PrefixCensus
import cProfile
class ColdScope(PrefixCensus,First):
    labels={160,28480,28560,28640,28660,34660,34820,40840,40900,40920}
class HotScope(Main):
    def __init__(self,loc,r):
        self.census=r.front.turn
        self.census('init')
        super().__init__(loc,r)
        self.census('begin')
    def frame(self,k):
        if k in (1,2,3,8,9,10,11,12,13,14,15,16,17,18,19,20):
            self.census('tick'+str(k) if k!=20 else None)
        return super().frame(k)
    def audit(self):
        self.census(None)
        for name,fn in dict(ctor=P.ScientificGuard.__init__,active=V,
                read_boundary=rt._capture_boundary,monitor=type(self.d['monitor']),observer=type(self.d['observer']),
                refresh=type(self.plant).observe,control=type(self.d['contract']).command,
                veto=self.w.veto.__class__,measurement=type(self.d['measurement_layer']),
                parent_class=type(self.plant),response=type(self.d['command_response_history'])).items():
            (out/(name+'.txt')).write_text(inspect.getsource(fn))
        super().audit()
if __name__=='__main__':dispatch_trial(HotScope,ColdScope)
