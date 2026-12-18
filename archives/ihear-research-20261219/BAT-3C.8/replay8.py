"""Sole MuJoCo owner. The only command inputs are the archived D5b rows.
The caller can take one measurement. Its only return is a one-byte buffer release.
This is a scientific replay with no B1 actuator, permission bit or issued receipt."""
from pilot8 import *
from types import SimpleNamespace as Box
from time import thread_time_ns as cpu
from traction_mpc_stage5.full3d_adaptive_integration_v1.command_response_history import CommandResponseHistory
import mmap,struct,pickle,traceback,resource
from statistics import mean
dt=250000
def at():return now(),cpu()
def watch():
    return dict(load=Path('/proc/loadavg').read_text(),mem=Path('/proc/meminfo').read_text(),cpu=Path('/proc/stat').read_text(),t=now())
class CaptureLog:
    def __init__(self):self.rows=[]
    def capture(self,s,t):
        if self.rows and (s<=self.rows[-1][0] or t<=self.rows[-1][1]):raise RuntimeError('CAPTURE_ORDER')
        self.rows.append((s,t))
def check_source(k,r,u,prior):
    if (not prior['applied'] or prior['native_steps']!=20 or r['receipt_index']!=2011+k or
       r['receipt_index']!=prior['receipt_index']+1 or r['start_physics_s']!=prior['end_physics_s'] or
       not u['applied'] or u['receipt']!=r['receipt_index'] or u['i']!=k or u['effect_step']!=40200+20*k
       or u['actual_predecessor']!=prior['receipt_index'] or u['source_step']!=40200+20*max(0,k-1)
       or u['effect']!=r['start_physics_s'] or u['source']!=r['source_sample_time_s']
       or r['command_torque_nm']!=u['torque'] or u['source_digest']!=r['source_schedule_digest']
       or not np.array_equal(u['actual_previous_torque'],prior['command_torque_nm'])):
        raise ValueError('HISTORY_OWNER')
def permitted(w,r,previous,revoked):
    if (revoked or not r['applied'] or r['receipt_index']!=w.active_receipt_index
        or r is not w.applied_commands[-1] or previous+1!=w.active_receipt_index or r['native_steps']>=20
        or r['native_steps']!=w.steps%20 or r.get('supervisor_mode')!='TRACK'
        or r['end_physics_s']!=w.plant.data.time or not np.array_equal(w.plant.last_joint_torque,r['command_torque_nm'])
        or not np.array_equal(w.plant.data.ctrl[w.plant.actuator_ids],r['command_torque_nm'])):
        raise RuntimeError('NATIVE_WATCHDOG')
class Frozen:
    def __init__(self):
        self.p=p=plant()
        self.m=layer(p)
        self.log=CaptureLog()
        self.true=FastMonitor(stage='TASK')
        self.w=w=ScientificPhysicsSession(dict(plant=p,measurement_layer=self.m,plan_lifecycle=self.log,true_physics_monitor=self.true))
        self.g=Guard(p,w)
        self.authority='D5b_REPLAY_ONLY'
        self.archive=get('receipts')
        self.transport=get('pipeline')
        self.phases=get('D_TRACE')
        self.sy=CommandResponseHistory()
        self.sy.rows.extend(q0['command_response_history']['rows'])
        self.pid=os.getpid()
        self.revoked=False
        w.steps=40200;w.active_receipt_index=2010
        w.applied_commands=list(lab.o['wall']['applied_commands'])
        assert len(w.applied_commands)==2011 and w.applied_commands[-1]['native_steps']==20
        assert np.array_equal(p.last_joint_torque,w.applied_commands[-1]['command_torque_nm'])
        self.original_capture=w.capture
        # Acquire at the new grid only after the last additional physical check.
        self.capture_due=True
        def boundary():
            assert not self.capture_due
            self.capture_due=True
        w.capture=boundary
        self.steps=[];self.packets=[];self.times=[];self.samples=[];self.buf=[];self.export=[]
        self.start_step=p.step_native
        self.original_true=self.true.observe
        def step():
            self.sa=at()
            self.start_step()
            self.sb=at()
        def observe(*a,**kw):
            self.ta=at()
            self.original_true(*a,**kw)
            self.tb=at()
        p.step_native=step;self.true.observe=observe
        self.g.physical()
    def publish(self,k):
        assert self.capture_due and self.w.steps==40200+20*k
        self.capture_due=False
        truth,m=self.original_capture(initial=(k==0))
        self.samples.append(m)
        stamp=self.w.samples[-1]['source_capture_ns']
        assert m.new_sample and m.sample_time_s==self.p.data.time and stamp==self.log.rows[-1][1]
        return m,stamp
    def advance(self,k,epoch,paced):
        w=self.w;p=self.p
        a=mark()
        if self.revoked or self.pid!=os.getpid() or self.authority!='D5b_REPLAY_ONLY':raise PermissionError('REVOKED')
        prior=w.applied_commands[-1]
        r=self.archive[k+1];u=self.transport[k]
        check_source(k,r,u,prior)
        if k and u['torque']!=self.transport[k-1]['candidate']:raise RuntimeError('D5_SHIFT')
        cmd=historic(r)
        ph=self.phases[k]['phase']
        if w.phase_records[-1]['phase']!=ph:
            w.phase_records.append(dict(phase=ph,start_physics_s=float(p.data.time),limit_s=spec.phase_timeout_s if hasattr(spec,'phase_timeout_s') else lab.o['config']['phase_timeout_s']))
        assert p.data.time==u['effect'] and p.data.time==self.samples[-1].sample_time_s
        assert self.samples[max(k-1,0)].sample_time_s==u['source']
        t0=mark()
        prepared=w.prepare_apply(cmd,source_sample_time_s=u['source'])
        assert prepared['source_capture_ns']==self.log.rows[max(0,k-1)][1]
        def writer():
            if self.revoked or self.pid!=os.getpid():raise PermissionError('REVOKED')
            self.wr=at()
            p.apply_executable_command(cmd)
            self.written=at()
        def commit(receipt):
            self.precommit=at()
            if not receipt['applied'] or receipt is not prepared or w.active_receipt_index!=2011+k:raise RuntimeError('WRONG_RECEIPT')
            receipt.update(supervisor_mode='TRACK',origin=self.authority,archive=k)
            self.sy.record(p.data.time,u['source'],cmd.force_total_n,cmd.moment_total_nm,
                         np.asarray(r['command_source_robot_point_m']),receipt_index=w.active_receipt_index)
            self.committed=at()
            self.export.append(self.sy.rows[-1])
        h=Indexed.apply(w,cmd,writer,source_sample_time_s=u['source'],commit=commit,prepared=prepared)
        t1=mark()
        base=epoch+k*H;begin=len(self.steps)
        for j in range(20):
            due=base+dt*j
            if paced and now()<due:study.rest_until(due)
            s=at()
            permitted(w,h,2010+k,self.revoked)
            v=at()
            w._step()
            q=at()
            self.g.physical()
            n=at()
            if w.limit_violations or w.steps!=40200+20*k+j+1:raise RuntimeError('PHYSICAL_LIMIT_OR_STEP')
            self.steps.append((due,s,v,self.sa,self.sb,self.ta,self.tb,q,n))
        t2=mark()
        assert h['native_steps']==20 and h['end_physics_s']==r['end_physics_s'] and self.capture_due
        assert self.written[0]<=h['apply_ns']<=self.committed[0]<=self.steps[begin][3][0]
        self.times.append((a,t0,t1,t2,self.wr,self.written,self.precommit,self.committed))
    def save(self,path,epoch,paced,env):
        w=self.w
        ref=np.load(lab.A/'physical.npz')['samples']
        native=np.array(self.g.native);d=native-ref[:len(native)]
        np.save(path/'physics.npy',native)
        np.save(path/'physical_clock.npy',np.array([[(a[0],a[1]) for a in v] for v in self.times],dtype=np.int64))
        np.save(path/'physical_resources.npy',np.array([v[:4] for v in self.times],dtype=np.int64))
        np.save(path/'native_clock.npy',np.array([x[1:] for x in self.steps],dtype=np.int64))
        np.save(path/'sensor_clock.npy',np.array(self.buf,dtype=np.int64))
        save(path/'historical_receipts.json',w.applied_commands[2011:])
        save(path/'history.json',self.sy.rows[-len(self.times):])
        save(path/'history_export.json',self.export)
        with gzip.open(path/'observed.pkl.gz','wb',compresslevel=1) as fp:pickle.dump(self.samples,fp,protocol=5)
        F=frames()
        different=[(k,n) for k,m in enumerate(self.samples) for n in m.__dataclass_fields__ if not np.array_equal(getattr(m,n),getattr(F[k].meas,n))]
        status=dict(pid=os.getpid(),cpu=list(os.sched_getaffinity(0)),epoch=epoch,paced=paced,native=len(native)-1,
             count=len(self.times),phase=w.phase_records,contact_violations=w.limit_violations,monitor=self.true.record(),fallback=self.g.b_fallback,
             first_diff=different[:3],measurement_mismatch=len(different),native_diff=int(np.count_nonzero(d)),max_diff=float(abs(d).max()),
             authority=self.authority,shadow_writes=0,observations=len(self.samples),warnings=self.p.warning_counts(),host=env)
        save(path/'replay.json',status)
        print('physical',len(self.times),len(native),different[:3],abs(d).max(),flush=True)
        assert not different and not d.any()
def takebyte(fd,expect):
    if os.read(fd,1)!=expect:raise RuntimeError('REPLAY_LINK')
def produce(path,mem,send,release,core,limit,paced):
    os.sched_setaffinity(0,{core})
    # Timer module was imported before fork. Re-open to measure the child's run queue.
    import timers
    timers.fd=os.open('/proc/thread-self/schedstat',os.O_RDONLY)
    env=[watch()]
    f=Frozen()
    os.write(send,b'R')
    epoch=struct.unpack('q',os.read(release,8))[0]
    for k in range(limit+1):
        due=epoch+k*H
        if now()<due:study.rest_until(due)
        a=mark()
        m,stamp=f.publish(k)
        b=mark()
        if k:takebyte(release,b'F')
        c=mark()
        raw=pickle.dumps((k,m,stamp,f.w.active_receipt_index),protocol=5)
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
    f.save(path,epoch,paced,env)
class Feed:
    def __init__(self,tag,limit=N,paced=True):
        self.path=Path('raw')/tag;self.path.mkdir(exist_ok=True)
        self.paced=paced;self.limit=limit;self.packets=[]
        self.early=tag.endswith(('C','D'))
    def start(self,up,pairs):
        readfd,w=os.pipe();r,free=os.pipe()
        mem=self.mem=mmap.mmap(-1,65536)
        core=int(os.getenv('PHYS_CPU','27'))
        assert core not in pairs and core!=2
        self.pid=os.fork()
        if not self.pid:
            os.close(readfd);os.close(free)
            try:produce(self.path,mem,w,r,core,self.limit,self.paced)
            except BaseException:
                traceback.print_exc()
                os._exit(1)
            os._exit(0)
        os.close(w);os.close(r)
        self.read=readfd;self.release=free
        takebyte(self.read,b'R')
        def kick(epoch):os.write(self.release,struct.pack('q',epoch))
        if up is None:
            self.epoch=now()+20_000_000;kick(self.epoch)
        else:
            import textwrap,types
            code=textwrap.dedent(inspect.getsource(Pipeline.poll))
            key='if not k:self.epoch=now()+20_000_000'
            assert code.count(key)==1
            d=dict(Pipeline.poll.__globals__,kick=kick)
            exec(code.replace(key,key+';kick(self.epoch)'),d)
            up.poll=types.MethodType(d['poll'],up)
    def take(self,k):
        start=mark()
        takebyte(self.read,b'M')
        receive=mark()
        size=struct.unpack('q',self.mem[:8])[0]
        i,m,stamp,parent=pickle.loads(self.mem[8:8+size])
        assert i==k and parent==2010+k and stamp<=now()
        os.write(self.release,b'F')
        end=mark()
        self.packets.append((start,receive,end))
        return lab.Frame(k,None,None,m,None,None,stamp)
    def finish(self):
        pid,code=os.waitpid(self.pid,0)
        os.close(self.read);os.close(self.release);self.mem.close()
        np.save(self.path/'sensor_receive.npy',np.array(self.packets,dtype=np.int64))
        assert pid==self.pid and code==0,(pid,code)
if __name__=='__main__':
    if sys.argv[1]=='smoke':
        f=Feed('smoke',30)
        f.start(None,list(map(int,os.environ['CPU_PAIR'].split(','))))
        for i in range(31):f.take(i)
        f.finish()
    else:
        from stream8 import controller
        tag=sys.argv[1]
        controller(tag,True,Feed(tag,paced=tag.startswith('native')))
