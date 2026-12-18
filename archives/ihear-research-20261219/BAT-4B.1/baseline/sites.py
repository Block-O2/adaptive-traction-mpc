"""Diagnostic-only CPU census and exact inputs. Not used for deadlines."""
from pace_guard import *
from counts import export
import cProfile,pstats,sys,tier4
from collections import Counter

class Seen(LeanEntry):
    def __init__(self,loc,r):
        super().__init__(loc,r)
        self.functions={'robot':tier4.robot,'env':type(self.guard.env),'cl':type(self.bounds),
          'pose':type(self.actual.attachment_from_cuff),'contract':type(self.config),
          'ex':speed.ex,'hist':type(self.ref_hist),'motion':type(self.d['monitor']),
          'measure':type(self.d['measurement_layer']),'obs_class':type(self.d['observer']),
          'sensor_model':type(self.actual._measured_robot_model),
          'eq':type(self.d['model']).mass_matrix,'writer':self.w.prepare_apply,
          'pguard':P.advance,'geom':type(self.d['model'].geometry)}
        for name,func in self.functions.items():
            (out/(name+'.txt')).write_text(inspect.getsource(func))
        self.seen=[];self.prf=cProfile.Profile()
    def wrap(self,p,n,fn):
        def probe(obj,*a,**kw):
            src=sys._getframe(1)
            sig=lambda x:hashlib.sha256(x.tobytes()).hexdigest()[:14] if type(x)==np.ndarray else type(x).__name__
            info=lambda f:str((Path(f.f_code.co_filename).name,f.f_code.co_name,f.f_lineno))
            r=fn(obj,*a,**kw)
            self.seen.append(dict(label=p.__name__+'.'+n,id=id(obj),who=info(src),caller=info(src.f_back),
                key=str([sig(x) for x in (*a,*kw.values())]),ret=sig(r),k=getattr(getattr(self,'f',None),'k',-1)))
            return r
        return probe
    def run(self,proc,ticks):
        with ExitStack() as stack:
            for typ,method in [(tier4.robot,'set_configuration'),(tier4.robot,'rigid_offset_jacobian'),
                       (type(self.guard.env),'margins'),(type(self.d['model']),'mass_matrix')]:
                stack.enter_context(patch.object(typ,method,self.wrap(typ,method,getattr(typ,method))))
            self.prf.enable()
            super().run(proc,ticks)
    def audit(self):
        self.prf.disable()
        export('calls',self.prf)
        a=[]
        for (path,line,key),(cc,n,t,x,by) in pstats.Stats(self.prf).stats.items():
            for (pp,ll,ff),num in by.items():
                if num[-1]>.00008:a.append(dict(tag=Path(path).name+':'+key,file=path,caller=Path(pp).name+':'+ff,cc=num[0],n=num[1],total_us=num[-1]*1e6))
        table('edges.csv',sorted(a,key=lambda x:-x['total_us']))
        table('signatures.csv',self.seen)
        return super().audit()

if __name__=='__main__':paced(Seen)
