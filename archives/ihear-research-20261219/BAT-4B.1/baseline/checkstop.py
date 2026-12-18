"""Original A.5 assessment plus live TRACK → STOP evidence. Never mutate a run."""
from evidence import source_for
from branches_stop import *
import shutil
def verify(tag):
    run=source_for(tag)
    src=run/'external'
    dst=out/tag
    dst.mkdir()
    for f in ('trial.json','native.npz'):shutil.copyfile(src/f,dst/f)
    r=assess(dst)
    u=read(src/'trial.json');pr=read(src/'proof.json');point=pr['trigger']
    cmd=read(src/'commands.json');recovery=point['k'] is None
    if recovery:
        p=np.load(run/'front.npz')['data']
        a=read(run/'external/receipt_span.json')
        ev=read(run/'edge_checks.json')[-1]
        assert len(p)==point['before'] and len(a)==len(cmd)+1 and u['phase']=='ACTIVE_RECOVERY' and u['at_s'] is None
        assert ev['decision']==point['cause'] and ev['confirmed'] is None and ev['steps_consumed']==0
        assert ev['parent']==a[0]['receipt_index'] and a[0]['receipt_index']==p[-1,1]
        assert ev['denied_ns']<=point['ns'] and ev['effect']==point['before'] and not (run/'D_RESULT.json').exists()
        h=np.load(run/'history_time.npy')
        assert len(h)==pr['world']+1 and np.all(np.diff(h)>0)
    else:
        a=read(run/'receipts.json')
        p=np.load(run/'physical.npy',mmap_mode='r');m=read(run/'D_RESULT.json')['m']
        assert len(p)==point['k']*20+m+1 and point['predecessor']==point['k']+a[0]['receipt_index']
    q=np.load(src/'native.npz')
    assert point['before']+r['steps']==pr['world'] and point['model']==[u['model_pointer'],u['data_pointer']]
    assert point['e']==u['trigger']==p[-1,0] and u['live_handoff'] and u['beta'] in (.8,.9) and pr['track_reissued']==False
    assert len(cmd)==len(u['writes'])==r['writes'] and cmd==a[-len(cmd):]
    last=a[-1-len(cmd)]
    assert last['native_steps']==20 and last['receipt_index']==point['predecessor']
    assert np.array_equal(last['command_torque_nm'],p[-1,7:13])
    prev=last
    for j,(rec,s) in enumerate(zip(cmd,u['writes'])):
        assert rec['applied'] and rec['receipt_index']==rec['parent']+1==prev['receipt_index']+1 and rec['external_owner']
        assert rec['start_physics_s']==prev['end_physics_s']==rec['source_sample_time_s']==s['cuff_time']
        assert rec['effect_step']==rec['source_step']==point['before']+20*j
        assert rec['source_capture_ns']<=rec['attempt_ns']<=rec['available_ns']<=rec['apply_ns']<=rec['ack_ns']
        assert rec['native_steps']==s['steps'] and rec['supervisor_mode']==s['mode'] and rec['command_torque_nm']==s['torque']
        prev=rec
    assert np.array_equal(p[-1,25:27],q['human_q'][0]) and np.array_equal(p[-1,27:29],q['human_v'][0])
    assert np.array_equal(p[-1,13:19],q['robot_q'][0]) and np.array_equal(p[-1,19:25],q['robot_v'][0])
    assert np.array_equal(p[-1,7:13],q['torque'][0])
    assert point['ns']<=cmd[0]['source_capture_ns'] and cmd[0]['supervisor_mode']=='EXTERNAL_STOP'
    gaps=np.array([x['ack_ns']-x['source_capture_ns'] for x in cmd])*1e-6
    servo=(a5/'runtime/robot_stop.py').read_bytes().replace(b'STOP_BETA = 0.8',b'STOP_BETA = '+str(u['beta']).encode())
    assert hashlib.sha256(servo).hexdigest()==u['servo_sha256']
    item=dict(case=tag,beta=u['beta'],k=point['k'],phase=u['phase'],cause=point['cause'],at_s=u['at_s'],trigger_id=point['predecessor'],
       first=safeint(cmd[0]['receipt_index']),steps=r['steps'],writes=r['writes'],duration=r['window_s'],hold=r['hold_s'],
       fast_human=r['human']['time_to_stay_low_s'],fast_robot=r['robot']['time_to_stay_low_s'],
       force=r['peak_force_N'],moment=r['peak_moment_Nm'],mapped=r['reaction_map_max_error_Nm'],
       shank_mm=r['calibrated_m']['distal_shank_m']['minimum']*1000,
       initial_ms=gaps[0],p50=np.percentile(gaps,50),p95=np.percentile(gaps,95),p99=np.percentile(gaps,99),max=max(gaps),
       status=pr['stop_outcome'],findings='|'.join(r['findings']))
    print(item)
    return item
safeint=int
if __name__=='__main__':
    data=[verify(t) for t in sys.argv[1:]]
    with open(out/'stops.csv','w') as h:
        w=csv.DictWriter(h,fieldnames=list(data[0]));w.writeheader();w.writerows(data)
