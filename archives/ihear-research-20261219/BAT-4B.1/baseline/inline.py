"""Earlier return of the irrevocable parent; no change to sensor or actuator phase."""
from sealpoly import *
class First(Early):
    sync_before=3
    def begin(self,d,count):
        require(count==self.m and self.m>=self.sync_before+2,'PREFIX_PHASE')
        return ParallelFront.begin(self,d,count-1-self.sync_before)
class Main(Steady):
    sync_before=3
    def begin_motion(self,count):
        if count==self.m and not self.w.steps%20:
            require(self.m>self.sync_before+2,'TASK_PHASE')
            return Overlap.begin_motion(self,count-1-self.sync_before)
        if count!=self.sync_before:return super().begin_motion(count)
        eng=self.engine;lane=eng.lane
        require(not eng.active and lane is not None,'INLINE')
        eng.lane=None
        try:Overlap.begin_motion(self,count)
        except BaseException:
            eng.lane=lane
            raise
        self.manual=lane
def dispatch_trial(cls=Main,front=First,fn=None,hook=None):
    if 'polynomial' in sys.argv:
        return poly(cls,front,fn,hook)
    return run(cls,front,fn,hook)
if __name__=='__main__':dispatch_trial()
