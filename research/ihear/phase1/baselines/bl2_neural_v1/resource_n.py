"""Per-batch host admission. Only the width argument to the existing job dispatcher is variable."""
from study import *
import fcntl
def headroom():
    check()
    active=subprocess.run(['systemctl','show','init.scope','-p','ActiveState','--value'],
                          capture_output=True,text=True,check=True).stdout.strip()
    if active!='active':raise RuntimeError(('host cleanup',active))
    memory={x.split(':')[0]:int(x.split()[1])//1024 for x in Path('/proc/meminfo').read_text().splitlines()}
    others=[]
    for file in Path('/proc').glob('[0-9]*/comm'):
        try:
            if file.read_text().startswith('python') and int(file.parent.name)!=os.getpid():
                others.append(int(file.parent.name))
        except (OSError,ValueError):pass
    return memory['MemAvailable'],len(others)
def guarded(module,maximum):
    original=module.batch
    def schedule(jobs,width):
        if all((R/n/'metrics.json').exists() for n in jobs):return original(jobs,1)
        waiting=False
        while True:
            mem,other=headroom()
            # Peak RSS per cold episode ~1.35 GiB. Keep headroom for peer processes and the OS.
            safe=(3 if mem>=5850 and other==0 else 2 if mem>=4650 and other<4 else
                  1 if mem>=3400 and other<8 else 0)
            if not other and time.monotonic()-start<600:safe=min(safe,2)
            if safe:break
            if not waiting:log(resource_wait=True,available_MiB=mem,peer_python=other)
            waiting=True
            time.sleep(30)
        actual=min(width,maximum,safe)
        log(admit=next(iter(jobs)),width=actual,available_MiB=mem,peer_python=other)
        return original(jobs,actual)
    module.batch=schedule
def main(mode,width):
    global start
    start=time.monotonic()
    assert mode in ['n3','authority','test'] and 1<=width<=3
    assert subprocess.check_output(['git','branch','--show-current'],text=True).strip()=='codex/bl0-recovery'
    assert subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()=='1adb1de177d6f5f32de6d01c4e629cbfae9ce121'
    keep=(P/'logs/continuation.lock').open('a')
    fcntl.flock(keep,fcntl.LOCK_EX|fcntl.LOCK_NB)
    mem,other=headroom()
    log(launch=mode,adaptive=sha(__file__),width=width,available_MiB=mem,peer_python=other)
    if mode=='n3':
        import campaign
        assert not (P/'protocol/frozen.json').exists()
        guarded(campaign,width)
        sys.argv=['campaign.py','n3',str(width)]
        campaign.main()
        log(n3='main training complete, evaluate extension evidence')
    elif mode=='authority':
        import authority_n
        guarded(authority_n,width)
        authority_n.run()
    else:
        import validation
        guarded(validation,width)
        validation.main()
if __name__=='__main__':main(sys.argv[1],int(sys.argv[2]))
