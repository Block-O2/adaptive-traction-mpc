"""Single physics owner, unchanged B1 worker and A5 compute. No command input from shadow."""
from replay8 import *
import replay8 as base
import stream8, textwrap, types

def index_fresh(w):
    # Private append-only session. CaptureLog.capture enforces strictly increasing
    # physical times before every append. An old or near-equal lookup still uses
    # the original reverse scan, error tolerance and recorded stamp.
    original=w.source_ns
    def source_ns(t):
        a=w.samples
        if a and float(t)-a[-1]['sample_time_s']>1e-12:
            return w.clock()
        return original(t)
    w.source_ns=source_ns

def produce9(path,mem,send,release,core,limit,paced):
    assert paced
    os.sched_setaffinity(0,{core})
    import timers
    timers.fd=os.open('/proc/thread-self/schedstat',os.O_RDONLY)
    env=[watch()];f=Frozen()
    optimized=path.name[-1] in '12'
    if optimized:index_fresh(f.w)
    assert ('source_ns' in vars(f.w))==optimized
    sealed=[None]*(limit+1)
    os.write(send,b'R')
    epoch=struct.unpack('q',os.read(release,8))[0]
    for k in range(limit+1):
        due=epoch+k*H
        if now()<due:study.rest_until(due)
        a=mark()
        assert a[0]>=due
        m,stamp=f.publish(k)
        b=mark()
        if k:takebyte(release,b'F')
        c=mark()
        raw=pickle.dumps((k,m,stamp,f.w.active_receipt_index),protocol=5)
        sealed[k]=at()
        assert len(raw)<len(mem)-8
        mem[:8]=struct.pack('q',len(raw))
        mem[8:8+len(raw)]=raw
        d=mark()
        os.write(send,b'M')
        e=mark()
        f.buf.append((a,b,c,d,e))
        if k<limit:f.advance(k,epoch,paced)
    takebyte(release,b'F')
    env.append(watch())
    np.save(path/'seal.npy',np.array(sealed))
    save(path/'binding.json',dict(index_fresh=optimized,producer=produce9.__name__,samples=len(sealed)))
    f.save(path,epoch,paced,env)

def release_by_packet(up):
    # All collection and qualification calls keep their original order and budgets.
    # If a due job is missing keep its original second, deadline-anchored collect.
    src=textwrap.dedent(inspect.getsource(Pipeline.poll))
    start='if not k:self.epoch=now()+20_000_000'
    sleep='if pace:study.rest_until(due)'
    assert src.count(start)==src.count(sleep)==1
    d=dict(Pipeline.poll.__globals__,kick=up.poll.__globals__['kick'])
    src=src.replace(start,start+';kick(self.epoch)').replace(sleep,'if pace and j and j.b==k+1 and not j.plan:study.rest_until(due)')
    exec(src,d)
    up.poll=types.MethodType(d['poll'],up)

class Channel(Feed):
    def __init__(self,tag,limit=N):
        super().__init__(tag,limit,True)
        self.early=True
        self.detail=[None]*(limit+1)
    def start(self,up,pairs):
        assert Feed.start.__globals__['produce'] is base.produce is produce9
        super().start(up,pairs)
        self.up=up
        if up is not None and self.path.name.endswith('2'):release_by_packet(up)
    def take(self,k):
        start=mark()
        takebyte(self.read,b'M')
        receive=mark()
        epoch=self.up.epoch if self.up is not None else self.epoch
        if receive[0]<epoch+k*H:raise ValueError('EARLY_SIGNAL')
        size=struct.unpack('q',self.mem[:8])[0]
        if not 0<size<len(self.mem)-8:raise ValueError('BAD_SIZE')
        i,m,stamp,parent=pickle.loads(self.mem[8:8+size])
        decoded=at()
        if i!=k or parent!=2010+k or not epoch+k*H<=stamp<=now():raise ValueError('SOURCE_OR_ORDER')
        os.write(self.release,b'F')
        end=mark()
        self.packets.append((start,receive,end))
        result=lab.Frame(k,None,None,m,None,None,stamp)
        self.detail[k]=(decoded,at())
        return result
    def finish(self):
        super().finish()
        np.save(self.path/'decoded.npy',np.array(self.detail))
def run(tag):
    assert tag[-1] in '012' and not (Path('raw')/tag).exists()
    base.produce=produce9
    stream8.controller(tag,True,Channel(tag))
    path=Path('raw')/tag
    assert np.load(path/'seal.npy').shape==(2388,2)
    assert load(path/'binding.json')['index_fresh']==(tag[-1]!='0')
    print('verified producer',tag)
if __name__=='__main__':run(sys.argv[1])
