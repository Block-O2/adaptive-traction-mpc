"""One owner per simulation process. No recovery attempt may issue another step."""
from common import now, store, out
from pathlib import Path
import os, traceback, signal, contextlib

class Run:
    def __init__(self):
        self.front=self.task=self.proc=self.wall=self.plan=None
        self.first=self.initial=None
        self.secondary=[]
        self.closed=False
        self.maintenance=False
        self.joined=False
        self.deferred=False
        self.persisted=False
        self.thread_start=set(os.listdir('/proc/self/task'))

    @contextlib.contextmanager
    def acquiring(self):
        # Defer a console interrupt until the fork has a registered owner.
        previous=signal.getsignal(signal.SIGINT)
        def record(sig,frame):self.deferred=True
        signal.signal(signal.SIGINT,record)
        try:yield
        finally:signal.signal(signal.SIGINT,previous)
        if self.deferred:raise KeyboardInterrupt('INTERRUPTED_DURING_STARTUP')

    def capture(self,error):
        if self.first is None:
            self.first=error
            eng=getattr(self.front,'engine',None)
            pending=eng.block.count if eng is not None and eng.active else 0
            self.initial=dict(at=now(),step=getattr(self.wall,'steps',0),issued=pending,kind=type(error).__name__,
                              message=str(error),trace=''.join(traceback.format_exception(error)))
        elif self.first is not error:
            self.secondary.append(dict(kind=type(error).__name__,message=str(error)))

    def cleanup(self,fn,*args):
        try:return fn(*args)
        except BaseException as error:self.capture(error)

    def stop(self,error=None):
        # No catch_up, fallback write, permission renewal or ACK synthesis.
        if self.wall is None:self.wall=getattr(self.front,'w',None)
        w=self.wall
        if w is not None:
            w.active=False
            if getattr(w,'end_ns',None) is None:w.end_ns=now()
        a=self.task
        s=getattr(a,'slot',None)
        if s is not None:s.revoke()   # leaves unknown latched
        for owner in (self.front,a):
            if owner is not None:owner.buffer=None
        if error is not None:
            self.capture(error)
            if a is not None and getattr(a,'status',None)=='RUNNING':
                a.status='FAILED'
                a.reason=self.initial['message']

    def shutdown_lane(self):
        eng=getattr(self.front,'engine',None)
        if eng is None or self.joined:return
        if eng.active:
            if self.task is None:self.cleanup(self.front.finish)
            else:self.cleanup(self.task._steady_finish_motion)
        self.cleanup(eng.close)
        self.joined=not eng.lane and not eng.active

    def end_session(self):
        self.stop()
        self.shutdown_lane()
        front=self.front
        if front and hasattr(front,'E') and not front.loaded and self.joined:
            if not hasattr(front,'length'):front.length=front.w.steps
            if front.engine.block.result==0:self.cleanup(front.collect)
        if self.wall is not None and not self.maintenance:
            self.cleanup(self.wall.release_runtime_maintenance)
            self.maintenance=True
        if self.plan is not None and not self.plan.closed:
            reason='RUN_ENDED_BEFORE_ACTIVATION' if self.first is None else self.initial['kind']+':'+self.initial['message']
            if self.first is not None and self.plan._outstanding is not None:
                self.cleanup(self.plan.fail_pending,reason)
            self.cleanup(self.plan.close,reason)

    def close(self):
        if self.closed:return
        self.end_session()
        if self.proc is not None:
            # The worker enumerates all rejected candidates and writes gzip
            # ONLY after receiving STOP. Link.close waits for EOF. Extend
            # that archival receive timeout locally, after execution ends.
            class ArchiveSocket:
                def __init__(self,sock):self.sock=sock
                def __getattr__(self,key):return getattr(self.sock,key)
                def settimeout(self,value):
                    self.sock.settimeout(900 if value==60 else value)
            link=self.proc.link
            link.sock=ArchiveSocket(link.sock)
            began=now()
            self.cleanup(self.proc.close)
            if self.proc.link.sock.fileno()!=-1:self.cleanup(self.proc.link.close)
            link.sock=link.sock.sock
            self.cleanup(store,'archive_stop.json',dict(start=began,end=now(),timeout_s=900))
        self.closed=True

    def audit(self):
        w=self.wall
        a=self.task
        slot=getattr(a,'slot',None)
        link=getattr(self.proc,'link',None)
        eng=getattr(self.front,'engine',None)
        states=getattr(w,'native_states',[])
        last=getattr(w,'archive_last',None)
        if last is None:last=states[-1]['command_id'] if states else None
        receipts=getattr(w,'applied_commands',[])
        denial=None
        if a is not None and slot is not None:
            try:a.verify_span(1)
            except Exception as e:denial=str(e)
            else:raise AssertionError('RESTARTABLE')
        pid=getattr(link,'pid',None)
        report=dict(first=self.initial,secondary=self.secondary,step=getattr(w,'steps',0),native_rows=len(states)+getattr(w,'archive_count',0),
            active=getattr(w,'active',False),writer=getattr(w,'active_receipt_index',None),last_physical=last,
            revoked=getattr(slot,'revoked',None),slot=getattr(slot,'item',None) is not None,
            unknown=bool(getattr(slot,'unknown',False) or getattr(self.front,'unconfirmed',False)),
            new_steps=sum(r['native_steps'] for r in receipts[last+1:]) if last is not None else None,
            last_receipt_steps=receipts[-1]['native_steps'] if receipts else None,
            buffer=any(getattr(obj,'buffer',None) is not None for obj in (a,self.front)),
            denial=denial,worker_pid=pid,reaped=pid is None or not Path('/proc',str(pid)).exists(),
            fd=-1 if link is None else link.sock.fileno(),
            lane_closed=eng is None or (self.joined and eng.closed and not eng.lane and not eng.active),
            extra_threads=sorted(set(os.listdir('/proc/self/task'))-self.thread_start),
            executor_closed=self.plan is None or self.plan.closed,maintenance=self.maintenance,
            persisted=self.persisted,status=getattr(a,'status',None),closed=self.closed)
        store('shutdown.json',report)
        if self.initial:store('first_error.json',self.initial)
        return report
