"""Linux live snapshots. Serial children preserve the exact episode_epoch."""
import os, sys, time, copy, pickle, random, multiprocessing as mp, hashlib, json
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from common import rt, np, execute, dump, H
from proposal import preview, policy, admission, bounded
from traction_mpc_stage5.full3d_adaptive_integration_v1.online_planning import _warm_planner_process

def digest(data):
    return hashlib.sha256(data).hexdigest()
def finger(run,payload):
    s=run['wall_session']
    l=run['plan_lifecycle']
    d=s.plant.data
    arrays={k:digest(np.asarray(getattr(d,k)).tobytes()) for k in
            ('qpos','qvel','qacc','qacc_warmstart','ctrl','act','qfrc_applied','xfrc_applied','mocap_pos','mocap_quat','userdata')}
    return dict(payload=digest(payload),plant=arrays,request=l._outstanding.request_id,
        version=vars(l.version_provider()),clock=d.time,native=s.steps,owner=s.active_receipt_index,
        receipts=len(s.applied_commands),samples=len(s.samples),history=len(run['trace']),
        states=sorted(run.keys()),rng=digest(pickle.dumps((random.getstate(),np.random.get_state()))))
def fresh(l):
    l._executor=ProcessPoolExecutor(max_workers=1,mp_context=mp.get_context('spawn'))
    l._executor.submit(_warm_planner_process).result(timeout=60)
def transition(trace,start,end):
    rows=[r for r in trace if r['stage']=='TASK' and start-1e-9<=r['time_s']<end-1e-9]
    dt=end-start
    if abs(len(rows)*.005-dt)>1e-7:raise ValueError(('missing physical intervals',start,end,len(rows)))
    costs=[float(sum(np.linalg.norm(r[k])*.005 for r in rows)) for k in ('cuff_force_world_n','cuff_moment_world_nm')]
    return dict(start=start,end=end,dt=dt,n=len(rows),JF=costs[0],JM=costs[1],reward=-costs[0])

class Hook:
    def __init__(self,mode,sites=None,client=None):
        self.mode=mode
        self.sites=sites or {}
        self.client=client
        self.events=[]
        self.child=False
        self.branch_key=None
        self.snapshots=[]
        self.timings={'physics_ns':0,'ticks':0}
    def install(self,out,capture):
        self.out=self.parent=out
        self.capture=capture
        self.original=rt.snapshot_task_call
        rt.snapshot_task_call=self.event
        native=rt.ScientificPhysicsSession._step
        def timed(s):
            t=time.perf_counter_ns()
            try:return native(s)
            finally:
                self.timings['physics_ns']+=time.perf_counter_ns()-t
                self.timings['ticks']+=1
        rt.ScientificPhysicsSession._step=timed
    def fork(self,i,payload):
        run=self.capture['runtime']
        l=run['plan_lifecycle']
        assert l.process_worker and (l._future is None or l._future.done())
        # This executor has no plant or controller memory, only by-value work.
        l._executor.shutdown(wait=True)
        l._executor=None
        import threading
        for trial in range(300):
            tids=os.listdir('/proc/self/task')
            kids=mp.active_children()
            if len(tids)==1 and not kids:break
            if trial in (0,299):
                print('barrier',trial,tids,threading.enumerate(),kids,
                      [(Path('/proc/self/task')/k/'comm').read_text().strip() for k in tids if (Path('/proc/self/task')/k/'comm').exists()],flush=True)
            time.sleep(.01)
        assert len(tids)==1 and not kids
        state=random.getstate();nstate=np.random.get_state()
        before=finger(run,payload)
        dump(self.out/f'snapshot_{i}.json',before)
        (self.out/f'planner_{i}.bin').write_bytes(payload)
        assert not any((self.out/'native').iterdir())
        for key in self.sites[i]:
            dest=self.parent.parent/f'{self.parent.name}_e{i}_{key}'
            dest.mkdir()
            start=time.monotonic()
            sys.stdout.flush();sys.stderr.flush()
            pid=os.fork()
            if pid==0:
                random.setstate(state);np.random.set_state(nstate)
                self.child=True;self.out=dest;self.branch_key=key;self.started=start
                restored=finger(run,payload)
                dump(dest/'fork.json',dict(parent=self.parent.name,event=i,action=key,restored=restored,
                    identical=restored==before,pid=os.getpid(),epoch=time.time()))
                assert restored==before
                fresh(l)
                return
            _,status=os.waitpid(pid,0)
            # Child writes while parent is paused. No path-dependent epoch change.
            native=self.parent/'native'
            assert native.parent==self.parent and not (dest/'native').exists()
            native.rename(dest/'native')
            native.mkdir()
            chk=dict(event=i,key=key,unchanged=finger(run,payload)==before,exit=os.waitstatus_to_exitcode(status),
                     wall=time.monotonic()-start)
            self.snapshots.append(chk)
            dump(dest/'joined.json',chk)
            print('JOIN',chk,flush=True)
            assert chk['unchanged'] and chk['exit']==0
        fresh(l)
    def event(self,planner,kw):
        t=time.monotonic()
        payload=self.original(planner,kw)
        i=len(self.events)
        run=self.capture['runtime']
        if not self.child and i in self.sites:self.fork(i,payload)
        req=run['plan_lifecycle']._outstanding
        stamp=req.source_sample_time_s
        trace=run['trace']
        if i:self.events[-1]['actual']=transition(trace,self.events[-1]['source'],stamp)
        key=self.branch_key or self.mode
        self.branch_key=None
        if key=='faults':key={0:'bad',1:'nan',2:'exception',3:'timeout',5:'outside'}.get(i,'B')
        row=dict(i=i,source=stamp,request=req.request_id,key=key)
        self.events.append(row)
        result=payload
        try:
            # Only an immutable copy of previous measured wrench, with its own stamp.
            m=trace[-1]
            assert m['time_s']<=stamp+1e-10
            measured=dict(measured_at=m['time_s'],force=m['cuff_force_world_n'].tolist(),
                          moment=m['cuff_moment_world_nm'].tolist(),source=stamp)
            obs=preview(payload,i,measured)
            row['obs']=obs
            if self.client:
                self.client.send((obs,self.events[-2]['actual'] if i else None,None))
                act=self.client.recv()
            else:
                act=bounded(lambda x:policy(key,x),copy.deepcopy(obs))
            row['proposal']=act
            result,row['gate']=admission(payload,obs,act,row)
        except Exception as e:
            row['gate']='fallback_B'
            row['reason']=repr(e)
        row['hook_ms']=(time.monotonic()-t)*1000
        print(self.out.name,i,key,row['gate'],row.get('reason',''),flush=True)
        return result
    def finish(self,result):
        run=self.capture.get('runtime',{})
        if self.events:
            stamp=float(run['plant'].data.time)
            self.events[-1]['actual']=transition(run['trace'],self.events[-1]['source'],stamp)
        dump(self.out/'events.json',dict(events=self.events,joins=self.snapshots,timing=self.timings,
             branch_wall=time.monotonic()-self.started if self.child else None))
        if self.client:self.client.send((None,self.events[-1]['actual'] if self.events else None,result))
        if self.child:os._exit(0)

if __name__=='__main__':
    name,mode=sys.argv[1:3]
    sites={int(k):v for k,v in json.loads(sys.argv[3]).items()} if len(sys.argv)>3 else {}
    case=int(sys.argv[4]) if len(sys.argv)>4 else 0
    execute(name,case,'dev',hook=Hook(mode,sites))

