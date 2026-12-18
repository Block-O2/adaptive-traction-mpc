"""Instruction census. Clock comparisons always use a separate fresh process."""
from both import *
from counts import export
import cProfile
class PrefixCensus(Both):
    labels={0,28460,28480,28500,28620,28640,28660,34660,34800,34820,40900,40920}
    def prepare_cold(self):
        super().prepare_cold()
        self.hist={};self.active_prof=None
    def turn(self,k):
        if self.active_prof:self.active_prof.disable()
        self.active_prof=None
        if k in self.labels or isinstance(k,str):
            self.active_prof=self.hist[k]=cProfile.Profile()
            self.active_prof.enable()
    def before_sample(self,w):
        self.turn(w.steps)
        super().before_sample(w)
    def save(self):
        self.turn(None)
        for name,prf in self.hist.items():export('cpu'+str(name),prf)
        super().save()
class JobCost(Joined):
    def __init__(self,loc,r):
        self.census=r.front.turn
        self.census('link')
        super().__init__(loc,r)
        self.census('begin')
    def frame(self,k):
        if k==1:self.census('usual')
        if k==8:self.census('reset')
        if k==9:self.census(None)
        return super().frame(k)
    def audit(self):
        functions=dict(boundary=rt.stationary_emitted_boundary,session=type(self.w).__base__,
              validator=rt.validate_activation,est=type(self.d['observer']),split=type(self.d['monitor']))
        for name,op in functions.items():
            (out/(name+'.txt')).write_text(inspect.getsource(op))
        super().audit()
if __name__=='__main__':shared(JobCost,PrefixCensus)
