"""Recovery bottleneck attribution. Scientific only, cProfile, no timing claims."""
from receive_gap import *
from counts import export
from audit_first import CounterFront
class Early(DenseFront):
    turn=CounterFront.turn
    def boot(self,*args):
        super().boot(*args);self.session_profiles={};self.active_prof=None
    def before_sample(self,w):
        self.turn(str(w.steps) if w.steps in (28500,28640,28660,28680,34840,34860,40920,40940) else None)
        return super().before_sample(w)
    def save(self):
        self.turn(None)
        for key,profile in self.session_profiles.items():export('cpu'+str(key),profile)
        super().save()
if __name__=='__main__':slack_run(SlackTask,Early,prepare_tight)
