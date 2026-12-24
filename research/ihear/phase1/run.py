"""Linux scientific-simulation entry point. No hardware modes."""
import sys,os,subprocess,json,hashlib,ctypes,platform,shutil
from pathlib import Path
import argparse
root=Path(__file__).resolve().parent
rt=root/'engine/rt7a'
def restrict():
    # Kernel read/execute allowlist inherited by every fork, compiler and exec.
    libc=ctypes.CDLL(None,use_errno=True)
    def call(f,*args):
        r=f(*args)
        if r<0:raise OSError(ctypes.get_errno(),os.strerror(ctypes.get_errno()))
        return r
    mask=1|4|8
    abi=call(libc.syscall,444,0,0,1)
    fd=call(libc.syscall,444,ctypes.byref(ctypes.c_uint64(mask)),8,0)
    includes=[root,Path(sys.prefix),Path(sys.base_prefix),Path(sys.executable).parent.parent,*map(Path,['/usr','/bin','/sbin','/lib','/lib64','/etc','/dev','/sys','/proc'])]
    for p in set(x.resolve() for x in includes):
        if not p.exists():continue
        assert p!=Path('/') and p!=Path.home() and (p==root or not (p/'.git').exists()),p
        handle=os.open(p,os.O_PATH|os.O_CLOEXEC)
        rule=(ctypes.c_uint32*3)(mask,0,handle)
        call(libc.syscall,445,fd,1,ctypes.byref(rule),0)
        os.close(handle)
    call(libc.prctl,38,1,0,0,0)
    call(libc.syscall,446,fd,0)
    os.close(fd)
    for p in [root.parent,Path('/mnt/c'),Path('/mnt/d'),Path.home()/'coding',Path.home()/'.codex']:
        if not p.exists():continue
        try:os.listdir(p)
        except PermissionError:
            print('Denied outside package:',p.name,flush=True)
            continue
        raise RuntimeError('outside directory readable: '+str(p))
    print('Landlock ABI',abi,'read isolation active',flush=True)
def main():
    if not __debug__ or sys.flags.optimize:raise RuntimeError('Do not run with -O')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('task',choices=['B16','RT7a','build','score','bl','verify','smoke'])
    parser.add_argument('person',nargs='?',default='P00',choices=['P0'+str(i) for i in range(5)])
    parser.add_argument('--isolate',action='store_true',help='require Linux Landlock read allowlist')
    a=parser.parse_args()
    if a.isolate:
        if platform.system()!='Linux' or platform.machine()!='x86_64':raise RuntimeError('Isolation requires Linux x86_64')
        restrict()
    if a.task!='verify':
        if sys.version_info[:2]!=(3,10):raise RuntimeError('Use CPython 3.10')
        if platform.system()!='Linux' or platform.machine()!='x86_64':raise RuntimeError('Requires Linux x86_64')
    for k,h in json.loads((root/'MANIFEST.json').read_bytes()).items():
        f=root/k
        if f.resolve()!=f or hashlib.sha256(f.read_bytes()).hexdigest()!=h:raise ValueError('changed input '+k)
    if a.task=='verify':
        import runpy
        return runpy.run_path(str(root/'tools/verify.py'))
    for folder in ('env','logs','raw','runs','work','scores','replay','results','models','figures','proof'):
        (rt/folder).mkdir(exist_ok=True)
    py=sys.executable
    os.chdir(rt)
    env={k:os.environ[k] for k in ['LANG','LC_ALL'] if k in os.environ}
    env.update(PATH=str(Path(py).parent)+':/usr/bin:/bin',HOME=str(rt/'env'),IHEAR_ROOT=str(root),IHEAR_PY=py,
        TMPDIR=str(rt/'env'),PYTHONPATH=str(root/'tools'),PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1',
        OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',NUMEXPR_NUM_THREADS='1',OMP_NUM_THREADS='1',
        IHEAR_AUDIT=str(rt/'logs'/(a.task+'-'+a.person+'.access')),BL0=str(root/'baselines/bl0_v1'),
        BL0_HOME=str(rt),XH_MODE='compute',XH_PERSON=a.person)
    def run(*args):subprocess.run([py,'-B','-u',*map(str,args)],env=env,check=True)
    if a.task in ('build','bl','score','smoke'):
        return run(root/'tools'/dict(smoke='smoke.py',build='build_native.py',bl='check_bl.py',score='score.py')[a.task],a.person)
    cpus=sorted(os.sched_getaffinity(0))
    if a.task=='B16':
        if not cpus:raise RuntimeError('no CPU available')
        os.sched_setaffinity(0,{15 if 15 in cpus else cpus[0]})
        tag='compute_'+a.person+'_B16'
        run('baseline_run.py',tag)
        run(Path(env['BL0'])/'reduce.py',tag)
        return
    roles=[15,23,10,26,25,27]
    if not set(roles)<=set(cpus):roles=[i for i in cpus if i!=2][:6]
    if len(roles)<6:raise RuntimeError('RT7a requires six distinct available CPU IDs besides 2')
    pair,phys,shadow,asset,cert=roles[:2],*roles[2:]
    env.update(CPU_PAIR=','.join(map(str,pair)),PHYS_CPU=str(phys),SHADOW_CPU=str(shadow),ASSET_CPU=str(asset),CERT_CPU=str(cert))
    if not (rt/'work/native.json').exists():run(root/'tools/build_native.py')
    native=json.loads((rt/'work/native.json').read_bytes())
    assert len(native)==5
    for k,h in native.items():
        p=root/k
        if not p.resolve().is_relative_to(root) or hashlib.sha256(p.read_bytes()).hexdigest()!=h:
            raise ValueError('native binary mismatch, run build in a fresh copy')
    run('run_rt.py','D2','s'+a.person,'science',a.person,'')
if __name__=='__main__':main()
