"""Case construction and experimental inputs only. No optimizer or online publication."""
import json, os
from dataclasses import replace
from pathlib import Path
import numpy as np
from traction_mpc_stage4.measurement import MeasurementCase,MeasurementNoise

def build_physical(case,person):
    if person.startswith('P'):return case
    b=json.loads(Path(os.environ['CL_RUN'],'anatomy.json').read_bytes())
    x=case['physical']
    for j,part in enumerate(('thigh','shank'),1):
        x[part+'_mass_scale']=b['mass'+str(j)]
        x[part+'_length_scale']=b['L'+str(j)]
        x[part+'_com_fraction']*=b['com'+str(j)]
        x[part+'_inertia_radius_fraction']*=b['gyr'+str(j)]
    for field,prefix in [('passive_stiffness_nm_rad','k'),('passive_damping_nms_rad','d'),('q_rest_deg','rest')]:
        x[field]=[b[prefix+'1'],b[prefix+'2']]
    return case

def measurement():
    x=json.loads(Path(os.environ['CL_RUN'],'measurement.json').read_bytes())
    return MeasurementCase(name='full3d_adaptive_v1',update_rate_hz=200.,latency_s=0.,
        noise=MeasurementNoise(force_std_n=x['noise_N'],moment_std_nm=x['noise_Nm']),
        force_bias_n=(x['bias_Fx'],0.,x['bias_Fz']),moment_bias_nm=(0.,x['bias_My'],0.),seed=x['seed'])

