"""Nonblocking stream. Only qualified parameters may return. No command channel."""
import os,sys,socket,subprocess,time
import numpy as np
from common import out,store

class Tap:
    def __init__(self):
        self.sent=0;self.error=None;self.times=[]
        self.dest=out/'shadow';self.dest.mkdir()
        self.tx,rx=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
        self.tx.setsockopt(socket.SOL_SOCKET,socket.SO_SNDBUF,1<<20)
        self.tx.setblocking(False)
        with (self.dest/'log').open('w') as log:
            env={k:v for k,v in os.environ.items() if k in ('PATH','HOME','LANG','TMPDIR','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS')}
            env.update(PYTHONPATH=os.environ['IHEAR_ROOT']+'/tools',IHEAR_ROOT=os.environ['IHEAR_ROOT'],IHEAR_AUDIT=os.environ['IHEAR_AUDIT'])
            self.child=subprocess.Popen([sys.executable,'-B','-u',os.path.abspath('cd_listener.py'),
                    os.environ.get('SHADOW_CPU','26')],env=env,cwd=self.dest,stdin=rx,stdout=log,stderr=log)
        rx.close()
        from common import lab
        self.applied(lab.belief)
        # Confirm initialization of L6 and its real static generation before
        # the first epoch. No warm-up measurement or fitted state is injected.
        import select
        if not select.select([self.tx],[],[],15)[0] or self.tx.recv(64)!=b'READY':
            self.close()
            raise RuntimeError('LISTENER_INIT')
    @staticmethod
    def encode(m):
        return np.r_[m.version,m.H,m.beta].tobytes()
    def applied(self,b):
        from continuous import snapshot
        self.confirm(self.encode(snapshot(b.value_state_record())))
    def confirm(self,msg):
        if not self.error:
            try:
                if self.tx.send(msg)!=len(msg):self.error='CONFIRM_SIZE'
            except OSError as e:self.error=str(e)
    def poll(self):
        if self.error:return
        try:msg=self.tx.recv(1024)
        except BlockingIOError:return
        except OSError as e:self.error=str(e);return
        if len(msg)!=136:self.error='bad offer';return
        return np.frombuffer(msg,dtype=np.float64)
    def push(self,k,f):
        if self.error:return
        t=time.monotonic_ns()
        try:
            a=f.meas
            if k!=self.sent or not a.new_sample or a.sample_time_s!=f.t:raise ValueError('TAP_CLOCK')
            msg=np.concatenate(([k,f.t,t],a.attachment_position_m,a.attachment_rotation_matrix.ravel(),
                a.attachment_angular_velocity_rad_s,a.attachment_velocity_m_s,a.cuff_force_vector_n,a.cuff_moment_vector_nm))
            if self.tx.send(msg.tobytes())!=27*8:raise ValueError('TAP_SIZE')
            self.sent+=1
            self.times.append(time.monotonic_ns()-t)
        except Exception as e:
            self.error=str(e)
            self.tx.close()
    def close(self):
        self.tx.close()
        try:code=self.child.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self.child.kill();code=self.child.wait();self.error='timeout'
        store('tap.json',dict(sent=self.sent,error=self.error,exit=code,pid=self.child.pid,ns=self.times))
