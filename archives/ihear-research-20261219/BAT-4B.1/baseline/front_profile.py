"""Call census for observed synchronous peaks only. No clock claims."""
from front_writer import *
from counts import export
import cProfile
class Probe(FrontC1):
    def before_sample(self,w):
        if getattr(self,'prof',None):self.prof.disable()
        super().before_sample(w)
        if w.steps in self.targets:
            self.prof=self.hist[w.steps]=cProfile.Profile();self.prof.enable()
    def handoff(self,loc):
        if getattr(self,'prof',None):self.prof.disable()
        for k,prof in self.hist.items():export('calls'+str(k),prof)
        env=rt._run_executed_case.__globals__
        functions=dict(scheduler=type(loc['scheduler']),selector=env['choose_feedback_commissioning_target'],
                       activation=rt._run_dev_a_active_recovery.__globals__.get('activation_validator'),
                       validation=env.get('activation_validation'),mechanics=env.get('MechanicsScreen'),
                       alignment=env.get('align_active_startup_reference'))
        for k,v in functions.items():
            if v:(out/(k+'.txt')).write_text(inspect.getsource(v))
        return super().handoff(loc)
if __name__=='__main__':
    x=Probe(int(sys.argv[1]),'science',build_span())
    x.hist={};x.targets={0,80,6100,18140,28160,28200,34180}
    x.run()
