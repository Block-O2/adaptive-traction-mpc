"""Portable mirror of b_fast_runtime_completion_v1/build_native.py."""
import os,sys
from pathlib import Path
import numpy,mujoco
from setuptools import setup,Extension
base=Path(os.environ['IHEAR_ROOT'])
build=base/'engine/rt7a/work/fast'
dest=base/'engine/scratch/engineering_repair_r2_n3/runtime/side_backend'
root=Path(mujoco.__file__).parent
os.chdir(base/'native')
sys.argv=[__file__,'build_ext','--force','--build-lib',str(dest),'--build-temp',str(build)]
setup(name='fast-native-research-v1',version='1.0',ext_modules=[Extension('fast_native',[str(base/'native/fast_native.cpp')],include_dirs=[numpy.get_include(),str(root/'include')],extra_objects=[str(root/'libmujoco.so.3.10.0')],runtime_library_dirs=[str(root)],language='c++',extra_compile_args=['-O3','-fno-fast-math','-ffp-contract=off'])])
