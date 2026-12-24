"""No plant imports or stepping. Test the real serializer and index verifier."""
from pathlib import Path
import numpy as np
import json,os,tempfile,resource,time,hashlib,gc,threading,shutil
import segments as sg
from rep_grid import timestamps,capacity
def rss():return int(next(x.split()[1] for x in Path('/proc/self/status').read_text().splitlines() if x.startswith('VmRSS:')))
def simulate(ticks):
    t=time.monotonic()
    init=rss()
    witness=timestamps(ticks)
    facts=[]
    with tempfile.TemporaryDirectory(dir='env') as tmp:
        root=Path(tmp)/'blocks'
        w=sg.Writer(root)
        h=hashlib.sha256()
        for i in range(0,ticks,sg.BLOCK):
            while w.q.qsize()>2 and not w.error:time.sleep(.002)
            n=min(ticks-i,sg.BLOCK)
            x,c=sg.arrays()
            x=x[:20*n];c=c[:20*n]
            j=20*i+np.arange(len(x))
            x[:]=j[:,None]
            x[:,0]=10.24+(j+1)*.00025
            x[19::20,0]=witness[i+1:i+n+1]
            x[:,1]=2048+j//20;c[:]=j[:,None]
            h.update(x.tobytes())
            w.put(dict(k=i,x=x,time=c,event=[dict(k=v) for v in range(i,i+n)]))
        w.stop()
        g=hashlib.sha256();k=0;prev=np.arange(-8,0)
        for d in sg.segments(root):
            x=d['x'];n=len(x)//20
            g.update(x.tobytes())
            assert k==d['k'] and np.array_equal(x[19::20,0],witness[k+1:k+n+1])
            assert np.array_equal(x[:,1],(np.arange(len(x))//20)+k+2048)
            assert np.array_equal(np.r_[prev,np.arange(k,k+n)],np.arange(k-8,k+n))
            k+=n;prev=np.arange(k-8,k)
        assert k==ticks and h.digest()==g.digest() and not w.worker.is_alive()
        def refuse(name,exc,test):
            try:test()
            except ValueError as ex:
                assert str(ex)==exc
                facts.append([name,str(ex)]);return
            raise AssertionError(name)
        for name,data in [('duplicate',w.idx[:1]*2),('missing',w.idx[1:]),('out_of_order',[w.idx[1],w.idx[0]])]:
            (root/'index.json').write_text(json.dumps(data))
            refuse(name,'SEGMENT_ORDER',lambda:list(sg.segments(root)))
        (root/'index.json').write_text(json.dumps(w.idx))
        with (root/'00000.pkl').open('ab') as f:f.write(b'bad')
        refuse('changed','SEGMENT_HASH',lambda:next(sg.segments(root)))
        refuse('history_gap','CONTROL_ORDER',lambda:sg.check_history(510,[dict(k=510),dict(k=512)]))
        size=sum(r['bytes'] for r in w.idx)
        peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    del x,c,d,w
    gc.collect()
    return dict(ticks=ticks,physical=False,rows=k*20,sha=h.hexdigest(),chunks=(k+sg.BLOCK-1)//sg.BLOCK,
        bytes=size,initial_kib=init,peak_kib=peak,final_kib=rss(),thread_closed=True,
        released=not root.exists(),cases=facts,elapsed_s=time.monotonic()-t)

if __name__=='__main__':
    results=[]
    for k in [30*2394+29*3,capacity(30,40)]:
        r=simulate(k);results.append(r);print(r,flush=True)
    Path('checks/storage_stress.json').write_text(json.dumps(results,indent=1))
