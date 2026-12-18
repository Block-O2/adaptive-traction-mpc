"""Instruction census of the *current* candidate. No clock claim."""
from receipted import *
from jobcost import PrefixCensus
import cProfile
from counts import export
class PrefixProfile(Accepted,PrefixCensus):
    labels={0,160,1100,8600,28480,28500,28660,35800,40920,40940,40960}
class ServiceProfile(Certified):
    def __init__(self,loc,r):
        self.label=r.front.turn
        self.label('init')
        super().__init__(loc,r)
        self.label('first')
    def frame(self,k):
        choices={1:'plain',9:'before',10:'jump',11:'after',19:None,30:'mid',40:None,80:'end',81:None}
        if k in choices:self.label(choices[k])
        return super().frame(k)
    def audit(self):
        self.label(None)
        # Only source with a file. No imported snapshot ever drives the plant.
        for name,v in dict(command=type(self.d['contract']).command,observer=type(self.d['observer']).update,
                           set_configuration=tier4.robot.set_configuration,model=type(self.d['model']),
                           controller=rt._execute_interval,geometry=type(self.d['model'].geometry)).items():
            try:(out/(name+'_op.txt')).write_text(textwrap.dedent(inspect.getsource(v)))
            except (OSError,TypeError):pass
        super().audit()
if __name__=='__main__':recorded(ServiceProfile,PrefixProfile)
