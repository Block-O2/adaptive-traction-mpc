import hashlib,json,subprocess,sysconfig
from pathlib import Path
import numpy as np, mujoco
m=Path(mujoco.__file__).parent
out='work/task_core'+sysconfig.get_config_var('EXT_SUFFIX')
cmd=['g++','-std=c++17','-O3','-fno-fast-math','-ffp-contract=off','-fPIC','-shared','-fvisibility=hidden',
     '-Wall','-Wextra','-I'+sysconfig.get_paths()['include'],'-I'+np.get_include(),'-I'+str(m/'include'),
     'src/task_core.cpp',str(next(m.glob('libmujoco.so.*'))),'-Wl,-rpath,'+str(m),'-o',out]
subprocess.run(cmd,check=True)
sym=subprocess.check_output(['nm','-D',out],text=True)
assert not any(t in sym for t in ('mj_step','mj_applyFT','arm_if_working','execute_span','offer_command'))
sha=lambda f:hashlib.sha256(Path(f).read_bytes()).hexdigest()
meta=dict(cmd=cmd,src=sha(cmd[cmd.index('src/task_core.cpp')]),binary=sha(out),
          mujoco_imports=[line.split()[-1] for line in sym.splitlines() if ' U mj_' in line])
Path('work/build.json').write_text(json.dumps(meta,indent=2))
print(meta)
