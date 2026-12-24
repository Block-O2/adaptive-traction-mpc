"""Read original end-of-RETURN data only. No package imports from the controller."""
from pathlib import Path
import csv, json, hashlib
import numpy as np

root = Path(__file__).resolve().parents[2]
out = root/'iHEAR-REP-1'
D = root/'BAT-4B.4-D'
def read(file):
    return json.loads(file.read_bytes())
def rows(file):
    with file.open(encoding='utf8') as h:
        return list(csv.DictReader(h))
def cases():
    yield 'D','P00',root/'iHEAR-FULL-AUDIT/runs/probe_frozen_v1'
    for group in ['science','paired']:
        for i in range(5):
            if group == 'science' and i == 1:
                continue
            yield group,f'P0{i}',root/f"iHEAR-XH5/runs/{group}_P0{i}_edge{('_v2' if i==0 else '')}"
    for i in [0,2]:
        yield 'live',f'P0{i}',root/f'iHEAR-FULL-AUDIT/runs/science_P0{i}_edge_live2'

def check(group, person, folder):
    trace = read(folder/'D_TRACE.json')
    rec = read(folder/'receipts.json')
    plans = rows(folder/'plans.csv')
    end = read(folder/'completion.json')
    last = plans[-1]
    t = len(trace)-1
    b = int(last['k'])+10
    src = int(last['source'])
    assert last['phase']=='RETURN' and last['kind']=='rest' and not last.get('new_end')
    assert end['commit']['accepted'] and end['projection']['ready'] and end['projection']['reference_ready']
    assert rec[-1]['lease_sha']==last['digest'] and rec[-1]['native_steps']==0
    assert rec[-1]['ack_ns']>=rec[-1]['installed_ns'] and 1<=b-t<=10 and (b-src)*5<100
    native = np.load(folder/'physical.npy')[1:]
    assert np.array_equal(native[:,1],np.repeat([r['receipt_index'] for r in rec[:-1]],20))
    assert np.array_equal(native[:,7:13],np.repeat([r['command_torque_nm'] for r in rec[:-1]],20,axis=0))
    if group=='D':
        whole = np.vstack([np.load(folder/'front.npz')['data'],native])
        assert whole.shape==(88840,37) and hashlib.sha256(whole.tobytes()).hexdigest()==read(D/'proof/entry.json')['result']['sha']
    ref = np.degrees([e['reference_q_rad'] for e in trace])
    vel = np.degrees(trace[-1]['estimated_state'][2:])
    first = next(k for k,r in enumerate(rec[1:],1) if not np.array_equal(r['q_ref_rad'],trace[0]['reference_q_rad']))
    assert rec[first]['native_steps']==20
    assert not np.any(trace[-1]['reference_dq_rad_s']+trace[-1]['reference_ddq_rad_s2'])
    return dict(group=group,person=person,T=t,B=b,spare_ms=5*(b-t),source=src,max_effect_age_ms=5*(b-src),
                duration_s=.005*t,first_request=int(plans[0]['source']),first_plan=int(plans[0]['k']),first_effect_ms=first*5,
                first_hip_deg=ref[0,0],first_knee_deg=ref[0,1],last_hip_deg=ref[-1,0],last_knee_deg=ref[-1,1],
                hold_knee_deg=ref[next(i for i,e in enumerate(trace) if e['phase']=='HOLD'),1],
                hip_deg_s=vel[0],knee_deg_s=vel[1],force_N=np.linalg.norm(trace[-1]['measured_force_n']))
if __name__=='__main__':
    assert __debug__
    cfg=read(root/'BAT-3C.2/evidence/D5b/runs/B/D_HANDOFF.json')['all_limits']
    assert np.allclose(np.degrees(cfg['outbound_goal_target_rad']),[120.,120.])
    data=[check(*c) for c in cases()]
    assert len(data)==12 and all(x['first_effect_ms']==60 for x in data)
    with (out/'tables/archive.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=data[0])
        w.writeheader()
        w.writerows(data)
    print(data[0], [x['spare_ms'] for x in data])
