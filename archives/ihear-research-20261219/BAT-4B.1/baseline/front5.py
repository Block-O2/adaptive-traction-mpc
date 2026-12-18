"""A5 numerical path for measured commissioning and recovery, overlap only irrevocable steps.
Return to the single owner before the last old step. The ack is mandatory before
integration. Also co-report the former stricter pre-grid ACK deadline."""
from front_overlap import *
class Front5(ParallelFront):
    c1b=True
    reserve_steps=1
    def begin(self,d,count):
        # m-1 irrevocable steps in the owner lane, the last one on the caller
        # after joining. This removes the inter-thread wake-up from the final 250 us.
        return super().begin(d,count-self.reserve_steps)
    def finish(self):
        super().finish()
        self.e['before_last_ns']=now()
        self.integrate(1)
    def integrate(self,count):
        # This is a strictly synchronous span. No other operation on mjData
        # can be enqueued until the C call has finished.
        eng=self.engine;worker=eng.lane
        require(not eng.active,'CONCURRENT_USE')
        eng.lane=None
        try:super().integrate(count)
        finally:eng.lane=worker
    def after(self,w):
        if self.strict and w.applied_commands[-1]['apply_ns']>self.e['deadline']:
            self.reject('ACK_WRITE_AVAILABILITY_UNCERTAIN')
        super().after(w)
    @contextmanager
    def install(self):
        old=rt._execute_interval;scoped=lab.tick42.scoped(old)
        def numerics(d,**k):
            oldmodel=speed.mo,speed.alloc,tier3.mo
            speed.mo=tier3.mo=d['model'];speed.alloc=d['allocator']
            x=np.cross
            np.cross=P.accel.cross
            require(speed.event is None,'NUMERIC_REENTRY')
            speed.event={}
            try:return scoped(d,**k)
            finally:
                speed.event=None;np.cross=x
                speed.mo,speed.alloc,tier3.mo=oldmodel
        stream8.apply_arm(5)
        try:
            with patch.object(rt,'_execute_interval',numerics),super().install():
                yield
        finally:stream8.apply_arm(0)
if __name__=='__main__':
    a=Front5(int(sys.argv[1]),sys.argv[2],build_span())
    a.run()
