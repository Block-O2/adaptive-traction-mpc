"""Supply measured TASK fields to the original read-only Phase B scorer."""
from cases import *
import sys,importlib.util,shutil
import numpy as np
LOC=STAGE/'scripts/high_rom_v1/summarize_phase_b.py'
spec=importlib.util.spec_from_file_location('original_scorer',LOC)
orig=importlib.util.module_from_spec(spec);spec.loader.exec_module(orig)
def read(p):return json.loads(p.read_text())
def dump(p,x):p.write_text(json.dumps(x))
def score(p,case,kind='MPC'):
    folder=p/'scoring';folder.mkdir(exist_ok=True)
    if kind=='B':
        nat=p/'native'
        if (nat/'summary.json').exists():
            shutil.copyfile(nat/'trace.npz',folder/'trace.npz');shutil.copyfile(nat/'summary.json',folder/'summary.json')
            status=read(nat/'summary.json')['status']
        else:status='EXCEPTION'
    elif (p/'native_metrics.json').exists() and (p/'D_TRACE.json').exists():
        meta=read(p/'native_metrics.json');r=read(p/'D_TRACE.json');s=read(p/'D_RESULT.json');status=s['status']
        ev=read(p/'D_EVENTS.json');tr=[{'from':e['old'],'to':e['new'],'time_s':e['time_s']} for e in ev if e['event']=='PHASE_CHANGE']
        if status=='COMPLETE':tr.append({'from':'RETURN','to':'COMPLETE','time_s':r[-1]['time_s']})
        get=lambda key:np.array([v[key] for v in r])
        task=dict(phase_transitions=tr,peak_robot_torque_fraction=meta['torque_fraction'],peak_force_n=float(np.max(np.linalg.norm(get('measured_force_n'),axis=1))),peak_moment_nm=float(np.max(np.linalg.norm(get('measured_moment_nm'),axis=1))),physics_duration_s=s['task_elapsed_s'],minimum_session_clearance_m_deployable=min(get('clearance_m')),minimum_true_physical_clearance_m_evaluation_only=meta['true_physics']['minimum_clearance_m']['TASK'])
        start=r[0]['time_s']
        timed=[dict(v,stage='TASK',original_request_stage=v.get('stage')) for v in meta['requests'] if v.get('source_sample_time_s',-1)>=start and str(v.get('stage','')).startswith('STAGE1G')]
        dump(folder/'summary.json',dict(status=status,task=task,timing=dict(requests=timed),qualification=dict(true_physics=meta['true_physics'])))
        np.savez_compressed(folder/'trace.npz',time_s=get('time_s'),stage=np.repeat('TASK',len(r)),evaluation_only_human_state_rad_rad_s=get('evaluation_only_human_state'),estimated_human_state_rad_rad_s=get('estimated_state'),cr12_dq_rad_s=get('robot_dq_rad_s'),actual_human_acceleration_valid=get('Human20ms_valid'),actual_human_acceleration_rad_s2=get('observed_acceleration_rad_s2'),dev_d_measured_sleeve_gap_m=get('sleeve_gap_m'))
    else:status=read(p/'run.json').get('status','EXCEPTION') if (p/'run.json').exists() else 'NOT_RUN'
    dump(folder/'HIGH_ROM_CASE_RESULT.json',dict(status=status))
    c=next((m for m in MATRIX['cases'] if m['sha256']==case['sha256']),dict(case_key=case['id'],physical_variant='interface_nominal',candidate='registered_sync',sha256=case['sha256'],path=case['path']))
    result=orig.score(folder,c,MATRIX['scoring'])
    dump(folder/'score.json',result)
    return result
if __name__=='__main__':print(score(Path(sys.argv[1]),registered()[int(sys.argv[2])],sys.argv[3])['pass'])

