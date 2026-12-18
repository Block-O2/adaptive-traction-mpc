import numpy as np,sysconfig,subprocess,time,json,hashlib
from pathlib import Path
lib='bat6'+sysconfig.get_config_var('EXT_SUFFIX')
flags=['g++','-std=c++17','-fPIC','-O3','-ffp-contract=off','-fno-fast-math','-fno-associative-math','-shared','-I'+sysconfig.get_path('include'),'-I'+np.get_include(),'fused.cpp','-o',lib]
t=time.monotonic_ns()
subprocess.run(flags,check=True)
a=time.monotonic_ns()
import bat6
b=time.monotonic_ns()
x=np.array([1.,3.,-2.])
st=time.monotonic_ns();z=bat6.vec(x,3);en=time.monotonic_ns()
assert np.array_equal(z,x)
d=dict(compiler=subprocess.check_output(['g++','--version'],text=True).splitlines()[0],flags=flags,build_ms=(a-t)/1e6,load_ms=(b-a)/1e6,first_us=(en-st)/1e3,binary=hashlib.sha256(Path(lib).read_bytes()).hexdigest())
print(d);Path('results/build.json').write_text(json.dumps(d,indent=1))
