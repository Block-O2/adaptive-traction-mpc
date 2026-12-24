"""Rebuild from the frozen C++ sources, preserving floating-point switches."""
import sys,sysconfig,subprocess,hashlib,json,os
from pathlib import Path
import numpy as np,mujoco
base=Path(os.environ['IHEAR_ROOT'])
inc=['-I'+sysconfig.get_path('include'),'-I'+np.get_include()]
m=Path(mujoco.__file__).parent
if mujoco.__version__!='3.10.0':raise RuntimeError(mujoco.__version__)
suffix=sysconfig.get_config_var('EXT_SUFFIX')
files={}
def record(p):files[p.resolve().relative_to(base).as_posix()]=hashlib.sha256(p.read_bytes()).hexdigest()
for lib,src in [('bat6','fused'),('guard6','guard6'),('local_kernels','kernels')]:
    dst=Path('providers')/(lib+suffix)
    flags=['g++','-std=c++17','-fPIC','-O3','-ffp-contract=off','-fno-fast-math','-fno-associative-math','-shared',*inc]
    subprocess.run(flags+[src+'.cpp','-o',str(dst.resolve())],cwd=base/'native',check=True)
    record(dst)
subprocess.run([sys.executable,'-B',str(base/'tools/build_fast.py')],check=True)
record(Path('../scratch/engineering_repair_r2_n3/runtime/side_backend')/('fast_native'+suffix))
subprocess.run([sys.executable,'-B','build.py'],check=True)
record(Path('work')/('task_core'+suffix))
Path('work/native.json').write_text(json.dumps(files,indent=1))
print('built',list(files))
frozen=json.loads((base/'evidence/frozen_rt7a.json').read_bytes())
gold=json.loads((base/'evidence/bat_original_hashes.json').read_bytes())
gold.update({'engine/rt7a/'+k:h for k,h in frozen.items()})
print('Binary SHA-256 identical to original:',[k for k,h in files.items() if h==gold[k]])
portable={k:hashlib.sha256(Path(k).read_bytes()).hexdigest() for k in frozen}
Path('work/portable_manifest.json').write_text(json.dumps(portable,indent=1))
