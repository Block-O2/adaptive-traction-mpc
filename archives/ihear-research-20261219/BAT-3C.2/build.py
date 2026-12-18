import numpy as np,sysconfig,subprocess,time,json,hashlib
from pathlib import Path
lib='local_kernels'+sysconfig.get_config_var('EXT_SUFFIX')
flags=['g++','-std=c++17','-fPIC','-O3','-ffp-contract=off','-fno-fast-math','-fno-associative-math','-shared','-I'+sysconfig.get_path('include'),'-I'+np.get_include(),'kernels.cpp','-o',lib]
t=time.monotonic_ns()
subprocess.run(flags,check=True)
a=time.monotonic_ns()
import local_kernels as k
b=time.monotonic_ns()
x=np.array([1.,3.,-2.]);y=x.copy()
t0=time.monotonic_ns();z=k.cross3(x,y);t1=time.monotonic_ns()
assert np.array_equal(z,np.cross(x,y))
d=dict(compiler=subprocess.check_output(['g++','--version'],text=True).splitlines()[0],flags=flags,build_ms=(a-t)/1e6,load_ms=(b-a)/1e6,first_cross_us=(t1-t0)/1e3,binary=hashlib.sha256(Path(lib).read_bytes()).hexdigest())
print(d);Path('bench/build.json').write_text(json.dumps(d,indent=1))
