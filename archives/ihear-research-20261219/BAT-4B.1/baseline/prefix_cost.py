"""Fresh closure run. Trace coarse host intervals in commissioning and recovery only."""
from phased import *
from time import thread_time_ns
import resource
class Before:
    def __init__(self,m):
        self.m=m;self.stage=[];self.r=[];self.n=[]
    @contextlib.contextmanager
    def scope(self):
        cap=W.capture;prep=W.prepare_apply;ap=W.apply;adv=W.next_control_tick
        outer=self
        def capture(w,*,initial=False):
            t=now();c=thread_time_ns()
            v=cap(w,initial=initial)
            e=dict(s=w.steps,phase=w.phase_records[-1]['phase'],before_ns=t,thread=c,source_ns=w.samples[-1]['source_capture_ns'],
                   after_ns=now(),cpu=thread_time_ns(),parent=w.active_receipt_index,epoch=w.epoch_ns)
            outer.r.append(e)
            return v
        def prepare(w,c,*,source_sample_time_s):
            e=outer.r[-1]
            e.update(ready_ns=now(),ready_cpu=thread_time_ns(),stage=w.phase_records[-1]['phase'])
            q=prep(w,c,source_sample_time_s=source_sample_time_s)
            e.update(prepared_ns=now(),prepared_cpu=thread_time_ns())
            return q
        def act(w,c,write,*,commit=None,prepared=None,**kw):
            e=outer.r[-1]
            e.update(prewrite_ns=now())
            def load():
                e['writer_ns']=now()
                write()
                e['available_ns']=now()
            v=ap(w,c,load,commit=commit,prepared=prepared,**kw)
            e.update(ack_ns=now(),active=w.active_receipt_index)
            return v
        def advance(w):
            e=outer.r[-1];e.update(released_ns=now())
            adv(w)
            e.update(end_ns=now(),end_cpu=thread_time_ns())
        with shifted(self.m):
            prep=W.prepare_apply;ap=W.apply;adv=W.next_control_tick
            with patch.object(W,'capture',capture),patch.object(W,'prepare_apply',prepare),patch.object(W,'apply',act),patch.object(W,'next_control_tick',advance):
                yield
    def done(self,loc):
        i=now();w=loc['runtime']['wall_session']
        self.r[-1]['handoff_ns']=i
        table('cost.csv',self.r)
        a=w.applied_commands
        assert len(self.r)==len(a) and all(x['s']==j*20 and x['parent']==j for j,x in enumerate(self.r))
        b=dict(proof=verify_prefix(loc,self.m),phases=w.phase_records,recovery=loc['recovery_result'])
        store('summary.json',b)
        for stage in ('COMMISSIONING','ACTIVE_RECOVERY'):
            rows=[r for r in self.r if r.get('stage')==stage]
            if not rows:continue
            for k in ['after_ns','ready_ns','prepared_ns','available_ns','ack_ns','end_ns']:
                v=[1e-6*(r[k]-r['before_ns']) for r in rows]
                print(stage,k,len(v),np.percentile(v,[50,95,99,100]),[(rows[z]['s'],round(v[z],3)) for z in np.argsort(v)[-4:]])
if __name__=='__main__':
    b=Before(int(sys.argv[1]))
    with b.scope():start(b.done)
