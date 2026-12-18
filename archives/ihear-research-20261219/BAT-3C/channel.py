"""Local seqpacket IPC. FAST never calls a blocking receive or sends an Owner."""
from pathlib import Path
import os,time,socket,pickle,hashlib,traceback,json
from types import SimpleNamespace
import numpy as np
import metering as m
from bridge import clean,jet,encode
from native_integration import model_key
from exact_runtime_reference import ExactSchedule
N=time.monotonic_ns
def encode_msg(z):
 b=pickle.dumps(z,protocol=5)
 return hashlib.sha256(b).digest()+b
def decode_msg(raw):
 if len(raw)<33 or raw[:32]!=hashlib.sha256(raw[32:]).digest():raise ValueError('IPC_FRAME')
 return pickle.loads(raw[32:])
def identity(s):
 # digest property may be memoized. Recompute from the actual coefficients.
 return ExactSchedule.digest.__get__(s,type(s))
def solve(bat,z):
 k=z['input'];t=z['token']
 held=k.get('held');elapsed=k['elapsed']
 bat.active=k.get('active');bat.proof=k.get('proof');bat.eta=(bat.active["time_s"]+held.duration_s) if held is not None else None
 if held is not None:
  if identity(held)!=held.digest or held.digest!=t['owner'] or not bat.active:raise ValueError('FORK_OWNER')
  if not np.array_equal(jet(held.sample(elapsed)),jet(k['x'])):raise ValueError('FORK_INPUT')
 if model_key(bat.b,bat.sch.clearance_evaluator)!=t['key']:raise ValueError('MODEL')
 if k['source']!=t['source'] or k['epoch_s']!=t['fork_s'] or k['task_phase'].value!=t['phase']:raise ValueError('SOURCE')
 view=SimpleNamespace(schedule=held,schedule_epoch_s=bat.active['time_s'] if bat.active else None,elapsed=lambda now:elapsed)
 r=dict(phase=t['phase'],time_s=t['fork_s'],source_s=t['source'],request_id=t['request'])
 packet,r=bat.review(view,k,r)
 if r['selected']=='new':
  r['origin_capture_ns']=t['capture']
  r['origin_source_s']=t['source']
 else:
  for name in ('origin_capture_ns','origin_source_s'):
   r[name]=bat.active.get(name) if name in bat.active else k['active'].get(name)
 return dict(packet=packet,proof=bat.proof,row=r)
def verify(ans,t,key,jet_now,world):
 if ans['token']!=t:raise ValueError('TOKEN')
 if 'error' in ans:raise ValueError(ans['error'])
 p=ans['packet'];s=p.normal;r=ans['row']
 if p.key!=key or key!=t['key'] or p.source!=t['source']:raise ValueError('MODEL_SOURCE')
 if (r['phase']!=t['phase'] or s.candidate.phase.value!=t['phase'] or r['request_id']!=t['request']
    or r['time_s']!=t['fork_s'] or r['source_s']!=t['source']):raise ValueError('PHASE_EPOCH')
 if identity(s)!=s.digest or r['digest']!=s.digest or r['choice']['digest']!=s.digest:raise ValueError('DIGEST')
 if ans['proof']!=(s.digest,world.V.tobytes(),world.A.tobytes(),world.ROM.tobytes()):raise ValueError('PROOF')
 q=jet(s.sample(0))
 if not np.isfinite(q).all() or not np.max(abs(q-jet_now))<=1e-10:raise ValueError('FORK_JOIN')
 return p
def worker(sock,bat,core,folder):
 os.sched_setaffinity(0,{core});m.reset()
 pid=os.getpid();log=[]
 sock.send(encode_msg(dict(ready=pid,core=core,at=N())))
 while True:
  raw=sock.recv(196608)
  if not raw:break
  z=decode_msg(raw)
  if z is None:break
  t=z['token']
  if folder is None:os.sched_setaffinity(0,{z['core']})
  a=m.bracket()
  try:
   res=solve(bat,z)
   if folder is None:
    rows=clean(bat.pools[-1].rows())
    for v in rows:v.pop('id',None)
    res['candidates']=hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()
  except BaseException as e:res=dict(error=repr(e),stack=traceback.format_exc())
  end=m.bracket()
  res.update(token=t,pid=pid,start=a,finish=end,input_sha=raw[:32].hex())
  raw=encode_msg(res)
  sent=N()
  sock.send(raw)
  log.append(dict(token=t,start=a,finish=end,send=sent,done=N(),size=len(raw),output_sha=raw[:32].hex(),error=res.get('error')))
 if folder:
  (folder/'worker.json').write_text(json.dumps(clean(log)))
  bat.archive(folder)
class Link:
 def __init__(self,bat,core,folder=None):
  a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
  self.pid=os.fork()
  if not self.pid:
   a.close()
   try:worker(b,bat,core,folder)
   except BaseException:traceback.print_exc();os._exit(3)
   os._exit(0)
  b.close();self.sock=a
  a.settimeout(30);self.hello=decode_msg(a.recv(2048));a.setblocking(False)
  assert self.hello['ready']==self.pid
  self.late=[]
 def submit(self,z):
  data=encode_msg(z)
  if self.sock.send(data)!=len(data):raise RuntimeError('IPC_PARTIAL')
  return data[:32].hex(),len(data)
 def try_recv(self):
  try:data=self.sock.recv(196608)
  except BlockingIOError:return None
  stamp=N()
  ans=decode_msg(data)
  ans.update(collected=stamp,decoded=N(),size=len(data),output_sha=data[:32].hex())
  return ans
 def close(self):
  # Off the execution path, after end_ns only.
  self.sock.settimeout(60)
  try:
   self.sock.send(encode_msg(None))
   while True:
    data=self.sock.recv(196608)
    if not data:break
    a=decode_msg(data);a.pop('packet',None);a.pop('proof',None);a.update(discard_ns=N())
    self.late.append(clean(a))
  finally:
   self.sock.close()
   assert os.waitpid(self.pid,0)[1]==0
