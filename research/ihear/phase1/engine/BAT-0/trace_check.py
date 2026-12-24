from world import *
for i,z in arc.snapshots.items():
    d=z['d'];t=arc.trace[z['idx']]
    obs=np.array([t['estimated_state'][:2],t['estimated_state'][2:],t['observed_acceleration_rad_s2']])
    err=np.max(abs(np.array(t['measured_force_n']+t['measured_moment_nm'])-FULL.calc('Full',*obs[:,None,:])[0]-d['residual']))
    dq=np.max(abs(np.array(z['ph'].physical(z['st']))-[t[k] for k in ('reference_q_rad','reference_dq_rad_s','reference_ddq_rad_s2')]))
    if d['phase']!=t['phase'] or abs(t['time_s']-d['time_s'])>1e-8 or err>1e-9 or dq>1e-10 or not d['normal_plan_applied']:
        print(i,d['phase'],t['phase'],t['time_s'],d['time_s'],err,dq,d['normal_plan_applied'])
for ver in ['n','n1','n2','n3']:
    folder='nominal_'+('c3' if ver=='n' else ver)
    row=read(R/('engineering_repair_r2_'+ver)/'evidence/runs'/folder/'plans.json')[-1]
    print(ver,row['task_elapsed'],row['velocity'],row['acceleration'],row['model'],row['goal'])
print(arc.entry, FLOOR)
