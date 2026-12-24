"""Append-only TASK archive. Only completed, immutable evidence enters the writer.
The execution lane never sees disk offsets. No control input comes from the archive.
"""
from pathlib import Path
import numpy as np
from time import monotonic_ns as ns,thread_time_ns as cpu
import queue,threading,os,pickle,json,hashlib,resource,traceback

BLOCK=512
SPAN=20*BLOCK
def arrays():
    return np.empty((SPAN,65),np.float64),np.empty((SPAN,3),np.int64)

def digest(p):
    with open(p,'rb') as f:
        h=hashlib.sha256()
        while b:=f.read(1024*1024):h.update(b)
        return h.hexdigest()

def segments(folder):
    p=Path(folder)
    data=json.loads((p/'index.json').read_bytes())
    k=0
    for ordinal,r in enumerate(data):
        if (r['first']!=20*k or r['ordinal']!=ordinal or r['k']!=k or r['n']>SPAN or r['n']<0
                or r['file']!=f'{ordinal:05}.pkl' or (ordinal+1<len(data) and r['n']!=SPAN)):
            raise ValueError('SEGMENT_ORDER')
        f=p/r['file']
        if not f.is_file() or digest(f)!=r['sha256']:raise ValueError('SEGMENT_HASH')
        with f.open('rb') as h:d=pickle.load(h)
        if d['k']!=k or d['x'].shape!=(r['n'],65) or d['time'].shape!=(r['n'],3):raise ValueError('BLOCK_INDEX')
        yield d
        k+=r['n']//20

def check_history(start,rows):
    if any(int(v['k'])!=start+i for i,v in enumerate(rows)):raise ValueError('CONTROL_ORDER')

class Writer:
    def __init__(self,folder):
        self.folder=Path(folder);self.folder.mkdir(exist_ok=False)
        self.q=queue.SimpleQueue()
        self.idx=[];self.error=None;self.stopped=False;self.sent=0;self.peak=0
        self.worker=threading.Thread(target=self.write,name='closed-history',daemon=True)
        self.worker.start()
    def put(self,payload):
        if self.error:raise RuntimeError(self.error)
        if self.stopped:raise ValueError('CLOSED')
        if payload['k']!=self.sent*BLOCK:raise ValueError('OFFSET')
        self.sent+=1
        self.q.put((ns(),payload))
        self.peak=max(self.peak,self.q.qsize())
    def write(self):
        try:
            if hasattr(os,'sched_setaffinity'):
                os.sched_setaffinity(0,{6})
            while True:
                item=self.q.get()
                if item is None:return
                received,d=item
                t=ns();c=cpu()
                ordinal=len(self.idx)
                x=d['x'];m=len(x)
                if m>SPAN or len(d['time'])!=m or x.shape[1]!=65:raise ValueError('PHYSICAL_ROWS')
                check_history(d['k'],d['event'])
                if not np.isfinite(x).all() or (len(x)>0 and not np.all(np.diff(x[:,0])>0)):raise ValueError('NATIVE_DATA')
                path=self.folder/f'{ordinal:05}.pkl'
                if 'prediction' in d:
                    pred=d.pop('prediction')
                    d['history_window']=[p[-1] for p in pred]
                    d['pred']=np.array([[np.concatenate((s.q,s.v,s.a,s.w,s.gap,s.bound))
                                    for s in p[:2]] for p in pred])
                    del pred
                with path.open('xb',buffering=1024*1024) as h:
                    pickle.dump(d,h,protocol=5)
                h=digest(path)
                row=dict(ordinal=ordinal,file=path.name,k=d['k'],first=d['k']*20,n=m,
                      sha256=h,bytes=path.stat().st_size,queued=received,start=t,
                      min_gap=x[:,2:7].min(axis=0).tolist() if m else [],
                      max_load=[float(np.max(np.linalg.norm(x[:,i:i+3],axis=1))) for i in (31,34)] if m else [],
                      control=len(d['event']),last_owner=int(x[-1,1]) if m else None)
                del item,x,d
                row.update(end=ns(),cpu_ns=cpu()-c,rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
                self.idx.append(row)
                with (self.folder/'journal.jsonl').open('a') as f:print(json.dumps(row),file=f)
        except BaseException:self.error=traceback.format_exc()
    def stop(self):
        if self.stopped:return
        self.stopped=True;self.q.put(None);self.worker.join()
        if self.error:raise RuntimeError(self.error)
        assert self.sent==len(self.idx)
        (self.folder/'index.json').write_text(json.dumps(self.idx,indent=1))
    def finish(self,t):
        if self.stopped:return
        self.take(t,True)
        self.stop()
    def take(self,t,final=False):
        # Hand off references only, including the completed native buffers.
        # No archive thread touches a live list, pointer, model, sensor or plan.
        begin=ns()
        a=self.sent*BLOCK
        n=t.trace_size-a*20
        assert 0<=n<=SPAN and (final or n==SPAN)
        def pop(z):
            piece=z[a:] if final else z[a:a+BLOCK]
            if not final:
                assert len(piece)==BLOCK
                # Only the evidence holder is consumed. Live inputs remain in
                # w, ref_hist, d, tapes, command_response_history and t.prev.
                z[a:a+BLOCK]=[None]*BLOCK
            return piece
        d=dict(k=a,x=t.native_records[:n],time=t.native_clocks[:n],trace=pop(t.history),
            frame=pop(t.frames),event=pop(t.events),prediction=pop(t.predictions),clock=pop(t.decisions),
            guard=pop(t.guard.fast))
        if not final:
            # Keep the last guard for WATCHDOG_ACK until the next interval.
            t.guard.fast[-1]=d['guard'][-1]
            assert not t.engine.active
            t.native_records,t.native_clocks=arrays()
            t.engine.rec=t.native_records;t.engine.times=t.native_clocks
        self.put(d)
        t.archive_cost.append(dict(start_k=a,native=n,final=final,ns=ns()-begin,depth=self.q.qsize()))

def materialize(t):
    from common import out,store,require
    if t.published:return
    t.published=True
    w=t.w
    stamp=ns()
    t.resources.writer.finish(t)
    rows=t.resources.writer.idx
    m=t.fast_monitor;stage=m.stage
    assert sum(r['n'] for r in rows)==t.trace_size
    w.archive_count=t.trace_size
    w.archive_last=next((r['last_owner'] for r in reversed(rows) if r['n']),None)
    store('archive.json',dict(block_ticks=BLOCK,queue_high=t.resources.writer.peak,
            drain_ns=ns()-stamp,rotation=t.archive_cost,bytes=sum(r['bytes'] for r in rows)))
    if t.trace_size:
        require(t.engine.block.result==0,'SPAN_ERROR')
        m.minimum_clearance_m[stage]=min([m.minimum_clearance_m[stage]]+[r['min_gap'][1] for r in rows if r['n']])
        m.step_count[stage]+=t.trace_size;m.interface_load_observation_count[stage]+=t.trace_size
        for i,attr in enumerate(['maximum_interface_force_n','maximum_interface_moment_nm']):
            v=getattr(m,attr)
            v[stage]=max([v[stage]]+[r['max_load'][i] for r in rows if r['n']])
    require(not t.need_compare and len(t.actual.interface_history)==t.orig_h,'UNEXPECTED_HISTORY_OWNER')
    t.actual.observe=t.saved_observe
    t.d['observer'].update=t.original_update
    t.sensor.read_sensor=t.cuff_backup

def proof(t):
    from common import out,store,require
    a=t.w.applied_commands[t.first:]
    n=len(t.frames)
    require(n*20==t.trace_size and n+1==len(t.history)==len(a),'HISTORY_COUNT')
    require(not t.slot.unknown and not t.w.limit_violations,'TAIL')
    i=0
    prior=None
    for d in segments(out/'segments'):
        x=d['x'];m=len(x)//20
        require(m*20==len(x) and len(d['frame'])==m and d['k']==i,'BLOCK_LENGTH')
        ids=t.first+i+np.arange(len(x))//20
        require(np.array_equal(ids,x[:,1]),'STEP_OWNER')
        if m:
            tau=np.repeat([r['command_torque_nm'] for r in a[i:i+m]],20,axis=0)
            require(np.array_equal(tau,x[:,7:13]),'ACTUAL_INPUT')
        for j,(e,h) in enumerate(zip(d['event'],d['trace'])):
            if prior is not None:
                last,l=prior
                require(h['time_s']==l[0] and np.array_equal(h['evaluation_only_human_state'],l[25:29]),'CHAIN')
                if 'sampled_parent' in last:
                    require(last['sampled_parent']==a[i-1]['receipt_index'] and
                      last['veto_source_ns']<=h['capture']==last['sampled_ns']<=last['veto_read_ns']<=last['authorized_ns']<=last['installed_ns']<=last['ack_ns'] and
                      (last['apply_ns']==last['available_ns'] if t.strict else last['installed_ns']<=last['apply_ns']<=last['ack_ns']) and
                      last['ack_ns']<=e['begin_ns'],'CURRENT_SAMPLE_ORDER')
                else:require(last['ack_ns']<h['capture'],'POST_COMMIT_SAMPLE')
            if i==n:
                assert e['k']==n and j==m
                prior=None;break
            captured,tau=d['frame'][j]
            r=a[i+1]
            require(r['effect_step']==t.step(i)+t.m and r['parent']==a[i]['receipt_index'] and
                   r['native_steps']==(20 if i+1<n else 0) and np.array_equal(tau,r['command_torque_nm']) and
                   r['start_physics_s']==a[i]['end_physics_s'] and
                   captured<e['candidate_ns']<=e['available_ns']<=e['apply_ns']<=e['ack_ns'],'CHAIN')
            prior=e,x[j*20+19].copy()
            i+=1
    require(i==n and prior is None,'INCOMPLETE_EVIDENCE')
    store('physical_proof.json',dict(commands=n,steps=20*n,first=t.first,last=a[-1]['receipt_index'],
         tail_steps=a[-1]['native_steps'],charged_predecessor=t.m,verified_native_torque=20*n,
         next_samples=n,nonempty_task_owners=sum(x['native_steps']>0 for x in a[1:]),
         terminal_unused_only=(t.m==20),limit_violations=t.w.limit_violations))

def runtime_chunks(folder,payload,encode):
    # Extract large sequential fields without calling _jsonable on a whole session.
    # The original runtime object itself and live containers are untouched.
    result=[];p=folder/'chunks';p.mkdir()
    wall=payload.get('wall_physics')
    for scope,y in [('wall',wall),('runtime',payload)]:
        if y is None:continue
        for k,value in list(y.items()):
            if not isinstance(value,(list,tuple)) or len(value)<BLOCK:continue
            n=40960 if k=='native_states_evaluation_only' else BLOCK
            paths=[]
            for i in range(0,len(value),n):
                start=ns()
                path=p/f'{k}_{i:06}.json'
                path.write_text(json.dumps(encode(value[i:i+n]),allow_nan=False,separators=(',',':')))
                row=dict(scope=scope,key=k,first=i,n=min(n,len(value)-i),file=path.name,
                   sha256=digest(path),bytes=path.stat().st_size,ns=ns()-start)
                result.append(row);paths.append(path.name)
            y[k]=dict(chunks=paths,count=len(value))
    if wall is not None:
        wall['task_native_index']='../segments/index.json'
    (p/'index.json').write_text(json.dumps(result,indent=1))


def snapshot(t,f,kind):
    """Capture dynamic, causal values only. Analysis never feeds back into a planner."""
    d=t.d
    def vectors(ob):
        # Include numeric internal state when exposed by the frozen implementation.
        z={}
        for k,v in getattr(ob,'__dict__',{}).items():
            if isinstance(v,np.ndarray) and v.size<=64 and v.dtype.kind in 'fi' and np.isfinite(v).all():
                z[k]=v.copy()
            elif isinstance(v,(float,int)) and np.isfinite(v):z[k]=v
        return z
    p=t.up.p
    t.boundary_snapshots.append(dict(event=kind,rep=t.rep,k=f.k,time_s=f.t,source=f.capture,
            q=f.obs.as_array().copy(),fast=f.fast.copy(),slow=f.slow.copy(),
            response=list(d['command_response_history'].rows[-4:]),
            ref=list(t.ref_hist.samples[-8:]),history_start=t.ref_hist.valid_since,
            signals={k:vectors(d[k]) for k in ('monitor','observer','measurement_layer','allocator')},
            measurement=vectors(f.meas),monitor=vectors(d['monitor'].latest),
            plan=p.lease.request,end=p.lease.end,plan_source=p.source,phase=p.phase.value,
            model=d['model_sequence'],mode=d['supervisor'].mode,command=t.w.active_receipt_index))

