"""Short call census. Not used to claim timing. No extra commands or clocks."""
from close_parent import *
from counts import export
import cProfile
class CounterFront(First):
    def boot(self,*args):
        super().boot(*args);self.session_profiles={};self.active_prof=None
    def turn(self,k):
        if self.active_prof is not None:self.active_prof.disable()
        self.active_prof=None
        if k is not None:
            self.active_prof=self.session_profiles[k]=cProfile.Profile()
            self.active_prof.enable()
    def before_sample(self,w):
        if w.steps>=40900:self.turn(str(w.steps))
        return super().before_sample(w)
    def save(self):
        self.turn(None)
        for key,profile in self.session_profiles.items():export('cpu'+str(key),profile)
        super().save()
class CounterTask(Closed):
    def __init__(self,loc,r):
        self.count=r.front.turn
        self.count('init')
        super().__init__(loc,r)
        self.count('setup')
    def frame(self,k):
        if k==1:self.count('steady')
        if k==9:self.count('recieve')
        if k==10:self.count('take')
        if k==11:self.count(None)
        return super().frame(k)
    def ready(self,p,f,phase,ref):
        if f.k==0:self.count('d5')
        return super().ready(p,f,phase,ref)
    def entry(self,f):
        self.count('entry')
        p=super().entry(f)
        self.count('bind')
        return p
    def audit(self):
        self.count(None)
        for name,func in (('gate',type(self.guard)),('sensor',type(self.sensor)),('calibration',type(self.sensor.case)),
                           ('model',type(self.d['model'])),('m0',upper.measured_residual),('gkey',lab.model_key),
                           ('constraint',type(self.d['authority'])),('fast_check',handoff.context),('reserve',handoff.reserve)):
            (out/(name+'.txt')).write_text(inspect.getsource(func))
        return super().audit()
if __name__=='__main__':whole(CounterTask,CounterFront,prepare_station)
