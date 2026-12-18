"""Discover the exact local BLAS/ABI; do not download or install anything."""
from boot import *
import subprocess,inspect
if __name__=='__main__':
    p=lab.sensor_plant()
    print('numpy',np.__version__)
    files=[x.split()[-1] for x in Path('/proc/self/maps').read_text().splitlines() if 'openblas' in x]
    data={}
    for path in sorted(set(files)):
        rows=[s for s in subprocess.check_output(['nm','-D',path]).decode().splitlines() if 'cblas_dgemv' in s or 'cblas_dgemm' in s or 'cblas_ddot' in s]
        data[path]=rows
    store('blas.json',data)
    for s in [p.step_native,p.control_feedback_velocity_snapshot,rt._start_scientific_session_epoch,rt.PlanLifecycle.__init__]:
        (out/(s.__name__+'.txt')).write_text(inspect.getsource(s))
    print(type(p),p.data.qpos.shape,p.data.qvel.shape)
    print('init',list(vars(p)))
    print('world',type(lab.mo),list(vars(lab.mo)))
    print('forces',p._interface_value)
    print('func',p.step_native.__module__)
    print('files',data)
