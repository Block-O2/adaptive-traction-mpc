"""Separate proof process. No access to actuators, state writer or planner socket.
The original planner hands off a *copy* only after its response has been sent.
"""
import inspect,socket,hashlib,os,time
from common import lab,planner,now,cpu,require,store,Box,Path
from cd_assets import make,install
from cd_worker import certify
channel=planner.channel
fault=os.environ.get('CD_FAULT','')
server=client=source=None
pid=None
logs=[]
def pair():
    a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
    for s in (a,b):s.setsockopt(socket.SOL_SOCKET,socket.SO_SNDBUF,1<<20)
    return a,b

def launch():
    global server,client
    # Keep the frozen Link and its checksum/clock order intact. Hook just the
    # two lifecycle points in the fork. No write into the upstream module file.
    assert hashlib.sha256(Path(channel.__file__).read_bytes()).hexdigest()=='f8f846e255a6fbacba07f5ada228cd362124ef5a67af65ea1731a1e4c96f8541'
    server,client=pair()
    client.setblocking(False)
    s=inspect.getsource(channel.worker)
    a='  log.append(dict(token=t,'
    b=' if folder:\n'
    assert s.count(a)==s.count(b)==1
    s=s.replace(a,'  if "static_session" in z and "error" not in res: bus.start(sock,bat)\n'+a)
    s=s.replace(b,'  if "trial" in z and "error" not in res: bus.after_reply(bat,z,res,log[-1])\n bus.close_worker()\n'+b)
    import sys
    channel.bus=sys.modules[__name__]
    exec(compile(s,'<RT planner post-send>','exec'),vars(channel))

def main_ready():
    server.close()
def start(normal,bat):
    global pid,source
    client.close()
    source,sink=pair()
    source.setblocking(False)
    server.setblocking(False)
    pid=os.fork()
    if pid==0:
        normal.close();source.close()
        try:
            os.sched_setaffinity(0,{int(os.environ['CERT_CPU'])})
            loop(sink,bat)
        except BaseException:
            import traceback
            traceback.print_exc()
            os._exit(3)
        os._exit(0)
    server.close();sink.close()

def after_reply(bat,z,res,record):
    t=z['token']
    n=now()
    item=dict(idx=t['request'],start=n,normal_sent=record['done'])
    logs.append(item)
    try:
        b,key,obs=z['trial']
        require(t['key']==lab.key and key[0]==lab.key[0]+1,'PREP_PRIOR')
        a=getattr(bat,'standby',None)
        fresh=a is None or a.key!=key
        if fresh:a=make(b)
        require(a.key==key,'STANDBY_KEY')
        bat.standby=a
        item.update(fresh=fresh,cache_ns=now()-n)
        # Input class belongs to the in-memory BAT world, so serialize the
        # original dataclass fields and restore the identical type at the peer.
        x=vars(bat.pools[-1].x)
        message=(z,res['packet'].normal,x,res['input_sha'],record['output_sha'])
        raw=channel.encode_msg(message)
        require(source.send(raw)==len(raw),'SHORT_SUBMIT')
        item.update(submitted=now(),bytes=len(raw))
    except Exception as e:item['reason']=repr(e)
    item.update(end=now())

def loop(sink,bat):
    record=[]
    delayed=False
    while True:
        msg=sink.recv(524288)
        if not msg:break
        n=now()
        try:
            z,s,x,inp,output=channel.decode_msg(msg)
            t=z['token']
            r=dict(idx=t['request'],start=n,core=27,pid=os.getpid())
            record.append(r)
            if fault=='expire' and not delayed:
                delayed=True
                time.sleep(.74)
            if t['key']!=lab.key:
                # A new generation becomes current here only on proof of its
                # later use by the ordinary solver. Previous trials grant nothing.
                prior=getattr(bat,'standby',None)
                require(prior and prior.key==t['key'] and prior.key[0]==lab.key[0]+1,'CERT_PRIOR')
                install(prior,bat)
                bat.standby=None
            ans=certify(bat,z,s,lab.world.Input(**x))
            if fault=='wrong_key' and 'trial' in ans:ans['trial']['key']=lab.key
            if fault=='wrong_proof' and 'trial' in ans:ans['trial']['proof']=None
            if 'decline' in ans:r['reason']=ans['decline']
            r['finish']=now()
            data=channel.encode_msg(dict(ans,token=t,input_sha=inp,output_sha=output,ready=r['finish']))
            if fault=='corrupt':data=b'\x00'*32+data[32:]
            require(server.send(data)==len(data),'SHORT_CERTIFICATE')
            r['sent']=now()
        except Exception as err:
            record.append(dict(start=n,error=repr(err)))
    store('certificate.json',dict(rows=record,pid=os.getpid(),affinity=sorted(os.sched_getaffinity(0))))
    sink.close();server.close()
def close_worker():
    if pid:
        source.close()
        _,status=os.waitpid(pid,0)
        store('post_send.json',dict(status=status,pid=pid,planner=os.getpid(),rows=logs))
        require(status==0,'CERT_EXIT')

def receive():
    try:msg=client.recv(524288)
    except BlockingIOError:return None
    if not msg:raise ConnectionError('CERT_CLOSE')
    return channel.decode_msg(msg)
