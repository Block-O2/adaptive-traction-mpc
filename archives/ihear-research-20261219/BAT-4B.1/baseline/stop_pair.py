"""Single-parameter isolation of the external, independent servo only.
No MPC weight, target, tracking gain or assessment threshold is a variable.
Use the exact archived trigger state and the original loaded fork and scorer.
"""
from branches_stop import *
import textwrap,robot_stop
def prior(label):
    if label=='approach350' or label=='above_tolerance':
        return loaded('old',label)[1:]
    if ':' in label:
        return loaded(*label.split(':'))[1:]
    if label=='historical420':
        p=original.history
        trace=read(p/'D_TRACE.json')
        i=min(range(len(trace)),key=lambda i:abs(trace[i]['task_elapsed_s']-.420))
        current,prior=trace[i],trace[i-1]
        grid=np.load(p/'dense.npy')
        n=np.abs(grid[:,0]-current['time_s']).argmin()
        assert abs(current['task_elapsed_s']-.42)<1e-8 and abs(grid[n,0]-current['time_s'])<1.e-10
        assert prior['native_steps']==20 and prior['receipt_index']==int(grid[n,-1]) and abs(prior['time_s']+.005-grid[n,0])<1.e-10
        return (p,current,prior,grid[n])
    p=a5/'evidence/branches'/label
    z=read(p/'trial.json')
    assert z['prior']['native_steps']==20 and abs(z['task_record']['time_s']-z['trigger'])<1.e-10
    return (p,z['task_record'],z['prior'],np.asarray(z['loaded_input']))

def applied(beta):
    assert .5<=beta<=1 and robot_stop.STOP_BETA==.8
    text=Path(robot_stop.__file__).read_bytes()
    assert text==(a5/'runtime/robot_stop.py').read_bytes()
    assert text.count(b'STOP_BETA = 0.8')==1
    code=text.replace(b'STOP_BETA = 0.8',b'STOP_BETA = '+str(beta).encode())
    path=out/('stop_'+str(beta)+'.py')
    path.write_bytes(code)
    env=dict(robot_stop.__dict__)
    exec(compile(code,str(path),'exec'),env)
    assert env['STOP_BETA']==beta
    return env['RobotStop'],hashlib.sha256(code).hexdigest()

def test(env,label,beta,window):
    name=label.replace(':','_')+'_b'+str(round(beta*100000))
    env['seed']=prior(label)
    cls,h=applied(beta)
    env.update(RobotStop=cls,STOP_BETA=beta)
    env['simulate'](types.SimpleNamespace(tag=name,window=window))
    p=out/name
    meta=read(p/'trial.json')
    meta.update(base_sha256=meta['servo_sha256'],servo_sha256=h,
                authorized_scope='independent_software_assessment_not_gate_C',as_released_A5=beta==.8)
    (p/'trial.json').write_text(json.dumps(meta))
    assert meta['beta']==beta and meta['omega']==8. and meta['transition_s']==0
    z=np.load(p/'native.npz')
    assert z['time'][0]==meta['trigger'] and np.array_equal(z['torque'][0],meta['prior']['applied_torque_nm'])
    r=assess(p)
    hold=[x for x in meta['writes'] if x['mode']=='EXTERNAL_HOLD']
    rest=meta['decomposition']
    assert np.max(np.abs(np.array(rest['raw'])-np.array(rest['damping'])-np.array(rest['support'])))<1e-10
    return dict(case=label,beta=beta,steps=r['steps'],writes=r['writes'],window=r['window_s'],
         first_hold_ms=(hold[0]['start']-meta['trigger'])*1e3 if hold else None,peak_F=r['peak_force_N'],peak_M=r['peak_moment_Nm'],
         robot_low=r['robot']['time_to_stay_low_s'],human_low=r['human']['time_to_stay_low_s'],hold_s=r['hold_s'],
         max_abs_a_hip=r['human']['peak_a'][0],max_abs_a_knee=r['human']['peak_a'][1],
         gap_mm=r['calibrated_m']['distal_shank_m']['minimum']*1000,saturated=r['saturated_writes'],
         fail=meta['failure'],findings='|'.join(r['findings']),servo_hash=h)
if __name__=='__main__':
    env=script()
    trials=[]
    for t in sys.argv[1:]:
        case,beta,window=t.split('=')
        trials.append(test(env,case,float(beta),float(window)))
        with open(out/'pair.csv','w') as h:
            w=csv.DictWriter(h,fieldnames=trials[0]);w.writeheader();w.writerows(trials)
