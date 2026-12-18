"""Counts only. Deterministic cProfile is never a timing sample."""
from overlap import *
import cProfile,pstats
def export(mode,pr):
    s=pstats.Stats(pr)
    rows=[]
    for (file,line,fn),(cc,n,t,c,calls) in s.stats.items():
        if c<.00003:continue
        rows.append(dict(file=file,line=line,name=fn,cc=cc,n=n,exclusive=t,all=c,
                         tag=Path(file).name+':'+str(line)+':'+fn))
    table(mode+'.csv',sorted(rows,key=lambda r:-r['all']))
class Profile(Overlap):
    def __init__(self,loc,r):
        self.first_profile=cProfile.Profile()
        self.other=cProfile.Profile()
        self.first_profile.enable()
        super().__init__(loc,r)
    def frame(self,k):
        if k==1:
            self.first_profile.disable();self.other.enable()
        return super().frame(k)
    def audit(self):
        self.other.disable();self.first_profile.disable()
        export('entry',self.first_profile);export('steady',self.other)
        d=self.d;w=self.w
        files=dict(wall=W.__base__,epoch=rt._start_scientific_session_epoch,plan=rt.ScientificPlanLifecycle,
                   measure=type(d['measurement_layer']),observer=type(d['observer']),split=type(d['monitor']),
                   admission=type(d['authority']),timekeeper=type(d['command_response_history']),
                   reference=type(d['contract'].reference_motion_history),commiss=rt._run_commissioning if hasattr(rt,'_run_commissioning') else rt.at_goal,
                   traj=type(self.plan),back=backup.Backup,frame_cls=lab.Frame)
        for key,fn in files.items():
            (out/(key+'.txt')).write_text(inspect.getsource(fn))
        super().audit()
if __name__=='__main__':trial(int(sys.argv[1]),int(sys.argv[2]),cls=Profile,setup=setup_parallel)
