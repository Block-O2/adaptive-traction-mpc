"""C1b step fields for both closed clocks and strict aborts. Offline only.
Writes only to CL_RUN, retains missing archives as a measured coverage gap.
"""
from inspect_permit import *
from itertools import groupby
H=250000
def val(a):return np.array([int(v) for v in a],np.int64)
def longest(b):
    return max([len(list(g)) for v,g in groupby(b) if v]+[0])
def ledger(tag):
    p=source_for(tag);d=load(p,'front')
    E=d['epoch'];N=d['n'];enforced=d['mode']=='enforce';paced=d['mode']!='science'
    assert d['m']==20
    doc=json.loads(gzip.open(p/'native/runtime_artifacts.json.gz','rb').read())
    w=doc['wall_physics'];applied=[a for a in w['command_receipts'] if a.get('applied')]
    assert w['epoch_ns']==E and doc['executor_closed']
    f=np.load(p/'front.npz')['data']
    c=np.load(p/'front_time.npy')
    assert len(c)==len(f)==N
    ev=read(p,'front')
    if d['task'] and (p/'grid.json').exists():
        task=np.load(p/'physical.npy')
        if len(task)>1:
            f=np.vstack([f,task[1:]])
            c=np.vstack([c,np.load(p/'native_clocks.npy')[:len(task)-1]])
        ev+=read(p,'latency')
    ev=[v for v in ev if v.get('ack_ns')]
    index=np.arange(len(f),dtype=np.int64);owner=index//20
    start=index*0.00025;end=(index+1)*0.00025;actual=f[:,0]
    assert np.allclose(end,actual,atol=1e-9,rtol=0)
    assert len(ev)+1==len(applied) and np.array_equal(owner,f[:,1])
    assert np.array_equal(np.bincount(owner,minlength=len(applied)),[v['native_steps'] for v in applied])
    assert np.all(c[:,2]>=c[:,1]) and np.all(c[1:,1]>=c[:-1,2])
    assert np.all(f[:,2:7]>=0) and np.array_equal(f[:,7:13],np.array([v['command_torque_nm'] for v in applied])[owner])
    commit=val([0]+[x['ack_ns'] for x in ev]);install=val([0]+[x['installed_ns'] for x in ev])
    write=val([0]+[x['available_ns'] for x in ev]);author=val([0]+[x.get('permitted_ns') or x['authorized_ns'] for x in ev])
    seq=np.arange(1,len(applied))
    assert np.all(commit[owner]<=c[:,1]) and np.all(install<=commit) and np.all(author<=install)
    assert np.all(author[1:]>=c[20*seq-1,2]) and np.all(write[1:]<=c[20*seq-1,1])
    # 0 at owner0 is "offline startup", never a made-up wall event.
    plan=E+index*H if paced else np.zeros_like(index)
    assert np.array_equal(plan,c[:,0])
    step_target=np.r_[0,np.maximum((write[1:]-E+H-1)//H,20*seq-1)] if paced else np.zeros(len(applied),dtype=int)
    q=np.r_[0,E+step_target[1:]*H-write[1:]] if paced else np.zeros(len(applied),dtype=int)
    if paced:assert min(q)>=0 and max(q)<=H and np.all(c[:,1]>=plan)
    earlier=step_target[1:]==seq*20
    if enforced:assert np.all(earlier)
    legal=np.zeros(len(applied),bool)
    if enforced:legal[:]=True
    arrays=dict(native_step_index=index,command_id=owner,physical_interval_start_s=start,
       physical_interval_end_s=end,measured_mujoco_time_s=actual,native_grid_start_ns=plan,
       native_grid_end_ns=plan+H if paced else plan.copy(),clock_applies=np.full(len(index),paced),
       host_step_start_ns=c[:,1],host_step_finish_ns=c[:,2],start_lag_ns=c[:,1]-plan if paced else plan.copy(),
       input_nm=f[:,7:13],raw_clearance_m=f[:,2:7],A_ns=write[owner],target=step_target[owner],Q_ns=q[owner],
       activation_ack_ns=commit[owner],installed_ns=install[owner],permit_ns=author[owner],
       startup_offline=owner==0,enforced=legal[owner])
    assert all(len(x)==len(f) for x in arrays.values())
    np.savez_compressed(out/(tag+'_step_truth.npz'),**arrays)
    s=w['native_states_evaluation_only']
    if s:
        assert len(s)==len(f) and np.array_equal([v['command_id'] for v in s],owner)
        assert np.array_equal([v['host_step_finish_ns'] for v in s],c[:,2])
    return dict(tag=tag,mode=d['mode'],END=len(f),original_native_rows=len(s),steps_derived_from_measured_clocks=len(c),last_owner=int(owner[-1]),
       reference_sha=sum(bool(r.get('reference_version')) for r in applied[1:]),ACKs=len(ev),
       coverage_violation=int(np.sum(~earlier)) if paced else None,
       max_lag_ms=(c[:,1]-plan).max()/1e6 if paced else None,slow_starts=int(np.sum(c[:,1]-plan>H)) if paced else None,
       worst_lag_stretch=longest(c[:,1]-plan>H) if paced else None,strictly_observed=len(c) if enforced else 0,
       gap_min_mm=f[:,2:7].min()*1000,sha256=sha(f))
if __name__=='__main__':
    data=[]
    for t in sys.argv[1:]:
        data.append(ledger(t))
        print(data[-1]);table('intervals',data)
