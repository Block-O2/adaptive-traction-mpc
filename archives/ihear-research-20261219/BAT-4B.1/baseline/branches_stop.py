"""R2-A.5 loaded fork. Seed only the pre-trigger boundary, command every following step anew."""
from evidence import source_for
import inspect,os,json,sys,csv,hashlib,types,time
from pathlib import Path
import numpy as np
out=Path(os.environ['CL_RUN'])
a5=Path('../scratch/engineering_repair_r2_a5').resolve()
sys.path.insert(0,str(a5))
import loaded_trial as original
from metrics import assess
def read(p):return json.loads(p.read_bytes())
def loaded(tag,k):
    if tag=='old':
        old=a5/'evidence/qualified/runs'/k
        p=np.load(old/'native.npz')
        meta=read(old/'trial.json')
        i=int(np.argmin(abs(p['time']-meta['trigger'])))
        prior=int(p['receipt'][i])
        assert p['time'][i]==meta['trigger']
        row=dict(time_s=p['time'][i],evaluation_only_human_state=np.r_[p['human_q'][i],p['human_v'][i]],
            robot_q_rad=p['robot_q'][i],robot_dq_rad_s=p['robot_v'][i],phase='OUTBOUND',task_elapsed_s=meta['requested_at_s'])
        prev=dict(receipt_index=prior,native_steps=20,applied_torque_nm=p['torque'][i])
        rr=read(old/'commands.json')
        v=next(z for z in rr if z['receipt_index']==prior)
        assert v['native_steps']==20 and v['applied'] and np.array_equal(v['command_torque_nm'],p['torque'][i])
        a,b=p['wrench'][i],p['human_a'][i]
        name=k
        c=old
    else:
        c=source_for(tag)
        meta=read(c/'D_RESULT.json');m=meta['m']
        assert meta['status']=='COMPLETE'
        receipts=read(c/'receipts.json')
        p=np.load(c/'physical.npy',mmap_mode='r')
        # Fork at an actual effect boundary after the last parent step.
        j=int(k);i=20*j+m
        t=p[i,0];prev=receipts[j]
        assert prev['applied'] and prev['end_physics_s']==t and prev['native_steps']==20
        assert p[i,1]==prev['receipt_index'] and np.array_equal(p[i,7:13],prev['command_torque_nm'])
        prev=dict(receipt_index=int(p[i,1]),native_steps=20,applied_torque_nm=p[i,7:13])
        row=dict(time_s=t,evaluation_only_human_state=p[i,25:29],robot_q_rad=p[i,13:19],robot_dq_rad_s=p[i,19:25],
           phase=receipts[j+1]['task_phase'],task_elapsed_s=t-p[0,0])
        a,b=p[i,31:37],p[i,29:31]
        name=tag+'_'+str(j)
    # Reuse only the actual pre-switch state and measured input; verify the
    # same retained quantities as loaded_trial. No post-trigger state is read.
    return name,c,row,prev,np.r_[row['time_s'],a,np.asarray(row['evaluation_only_human_state']),b]
def script():
    s=inspect.getsource(original.simulate)
    old=s[s.index('    folder = '):s.index('    prior_torque=')]
    s=s.replace(old,"""    folder=output/args.tag
    folder.mkdir()
    archive,row,previous,loaded=seed
    data=loaded[None];n=0
    assert previous['native_steps']==20
""")
    (out/'adapted_loaded.py').write_text(s)
    env=dict(original.simulate.__globals__,output=out)
    exec(compile(s,'<original R2-A.5 loaded physical branch>','exec'),env)
    return env
def main():
    env=script()
    results=[]
    for key in sys.argv[1:]:
        tag,k=key.split(':')
        name,*seed=loaded(tag,k)
        env['seed']=seed
        env['simulate'](types.SimpleNamespace(tag=name,window=5.))
        folder=out/name
        r=assess(folder)
        v=dict(case=key,source=name,trigger=r['at_s'],steps=r['steps'],writes=r['writes'],duration=r['window_s'],
             low_robot=r['robot']['time_to_stay_low_s'],low_human=r['human']['time_to_stay_low_s'],hold=r['hold_s'],
             shank=r['calibrated_m']['distal_shank_m']['minimum'],peak_F=r['peak_force_N'],peak_M=r['peak_moment_Nm'],
             findings='|'.join(r['findings']))
        if tag=='old':
            d=np.load(seed[0]/'native.npz');p=np.load(folder/'native.npz')
            i=int(np.argmin(abs(d['time']-p['time'][0])))
            common=min(len(p['time']),len(d['time'])-i)
            v['shared']=common
            for n in ('human_q','human_v','torque'):
                v['max_error_'+n]=np.max(abs(p[n][:common]-d[n][i:i+common]))
        results.append(v)
        with open(out/'branches.csv','w') as h:
            w=csv.DictWriter(h,fieldnames=list(dict.fromkeys(k for v in results for k in v)))
            w.writeheader();w.writerows(results)
if __name__=='__main__':main()
