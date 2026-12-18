"""Additional per-native-step counters. Separate process, timing is diagnostic only."""
from serial_owner import *
@contextmanager
def meter():
    base=span.generate
    def gen():
        raw=base()
        pos='extern "C" void execute_span(Span* a){'
        raw=once(raw,pos,Path('native_probe.cpp').read_text()+'\n'+pos)
        raw=once(raw,'        wait_release(t[0]);','''        if(meter_n>=100000){a->result=-68;return;}
        Int *pstat=meter[meter_n++];
        pstat[0]=nanosec();sample_who(pstat+3);
        wait_release(t[0]);''')
        raw=once(raw,'        t[1]=nanosec();','''        sample_who(pstat+9);pstat[1]=t[0];pstat[2]=a->id;
        t[1]=nanosec();''')
        return raw
    with patch.object(span,'generate',gen):yield
class Observed(Accepted):
    def save(self):
        super().save()
        if not hasattr(self,'nativeinfo'):return
        buf=np.zeros((100000,15),dtype=np.int64)
        fn=self.resources.lib.schedule_data
        fn.argtypes=[ctypes.c_void_p,ctypes.c_int]
        fn.restype=ctypes.c_int
        k=fn(buf.ctypes.data,len(buf))
        require(k==self.w.steps and min(buf[:k,3].min(),buf[:k,9].min())>=0,'COUNTERS')
        np.save(out/'physical_thread.npy',buf[:k])
        store('counter_schema.json',dict(rows=k,fields=['wait_start','release','owner']+
          [t+n for t in ('before_','after_') for n in ('cpu','nvcsw','nivcsw','minor','major','logical_cpu')]))
if __name__=='__main__':
    require(sys.argv[5]=='diagnostic','PROFILING_ONLY')
    with meter():
        if 'inline' in sys.argv:
            with coalesce(),packet_scope(),inline_actor():fast_trial(One,Observed,share_robot)
        else:recorded(front=Observed)
