"""One outstanding make-ready slot in the control address space. Never write a live namespace."""
import os,queue,threading,time
from common import now,cpu,lab,store,require,Box,replace
from cd_assets import belief,prepare,snapshot

class AssetSlot:
    def __init__(self):
        self.jobs=queue.SimpleQueue()
        self.answers=queue.SimpleQueue()
        self.log=[]
        self.running=False
        self.ready=threading.Event()
        self.worker=threading.Thread(target=self.run,name='model-preparation',daemon=True)
        self.worker.start()
        require(self.ready.wait(10),'ASSET_INIT')
    def run(self):
        os.sched_setaffinity(0,{int(os.environ['ASSET_CPU'])})
        self.ready.set()
        while True:
            job=self.jobs.get()
            if job is None:return
            t,previous,key,msg=job
            tick=now();c=cpu()
            row=dict(offer=int(msg[0]),start=tick,core=int(os.environ["ASSET_CPU"]),prior=key)
            try:
                require(previous is lab.belief and key==lab.key,'SUPERSEDED')
                b=belief(previous,msg)
                a=prepare(t,b)
                a.parent=key
                a.updater=replace(t.loc['updater'],value=b)
                a.model=snapshot(b.value_state_record())
                from tap_c1 import Tap
                a.notice=Tap.encode(a.model)
                require(a.model.version==a.key[0] and len(a.notice)==16*8,'NOTICE')
                a.ns=now()-tick;a.cpu=cpu()-c
                require(key==lab.key and b.sequence==key[0]+1,'GENERATION_RACE')
                row.update(key=a.key,elapsed_ns=a.ns,cpu_ns=a.cpu)
                reply=(a,None)
            except Exception as err:
                row.update(error=repr(err))
                reply=(None,repr(err))
            self.log.append(row)
            self.answers.put(reply)
    def submit(self,t,msg):
        require(not self.running,'DOUBLE_BUFFER_FULL')
        self.running=True
        self.jobs.put((t,lab.belief,lab.key,msg))
    def take(self):
        try:r=self.answers.get_nowait()
        except queue.Empty:return None,None
        self.running=False
        return r
    def close(self):
        self.jobs.put(None)
        self.worker.join(timeout=10)
        require(not self.worker.is_alive(),'ASSET_DRAIN')
        store('assets.json',dict(rows=self.log,core=int(os.environ["ASSET_CPU"]),closed=True))
