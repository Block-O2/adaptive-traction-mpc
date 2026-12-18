"""A.5 timing incompatibility experiment. Loaded fork, no TRACK after the fork.
Start at the last real boundary with 20 authorised steps. Replay only that
single input. New independent STOP uses a fresh sensor with an explicit delay.
Unmodified A.5 assessor is called even for delays and its refusal is recorded.
"""
from stop_pair import *
from measure import motion
from window_cost import table
def release(label):
    # Obtain just the current state and command at the last TRACK opening.
    if label=='approach350':
        p=a5/'evidence/qualified/runs'/label
        archive=read(p/'trial.json')
        data=np.load(p/'native.npz')
        i=int(np.argmin(abs(data['time']-archive['trigger']))) - 20
        row=dict(time_s=data['time'][i],evaluation_only_human_state=np.r_[data['human_q'][i],data['human_v'][i]],
           robot_q_rad=data['robot_q'][i],robot_dq_rad_s=data['robot_v'][i],task_elapsed_s=.345,phase='OUTBOUND')
        parent=int(data['receipt'][i])
        use=next(x for x in read(p/'commands.json') if x['receipt_index']==parent+1)
        assert use['applied'] and use['native_steps']==20 and use['start_physics_s']==row['time_s']
        cmd=use['command_torque_nm']
        loaded=np.r_[row['time_s'],data['wrench'][i],row['evaluation_only_human_state'],data['human_a'][i]]
        old=data['torque'][i]
    elif label=='return7500_b08':
        p=original.pilot
        trace=read(p/'D_TRACE.json')
        ix=min(range(len(trace)),key=lambda j:abs(trace[j]['task_elapsed_s']-7.495))
        row=trace[ix];assert abs(row['task_elapsed_s']-7.495)<1e-9 and row['native_steps']==20
        data=np.load(p/'dense.npy');i=int(np.argmin(abs(data[:,0]-row['time_s'])))
        parent=int(data[i,-1])
        assert parent+1==row['receipt_index'] and trace[ix-1]['receipt_index']==parent and abs(row['time_s']-data[i,0])<1e-10
        cmd=row['applied_torque_nm'];old=trace[ix-1]['applied_torque_nm'];loaded=data[i,:13]
    else:
        tag,k=label.split(':');p=source_for(tag)
        assert read(p/'D_RESULT.json')['m']==20
        _,_,row,pre,loaded=loaded_case(tag,str(int(k)-1))
        parent=pre['receipt_index'];old=pre['applied_torque_nm']
        use=read(p/'receipts.json')[int(k)]
        assert use['applied'] and use['receipt_index']==parent+1 and use['start_physics_s']==row['time_s'] and use['native_steps']==20
        cmd=use['command_torque_nm']
    return p,row,dict(receipt_index=parent+1,native_steps=20,applied_torque_nm=cmd),loaded,old
loaded_case=loaded
def renew(a,b,c):
    assert a.count(b)==1,b
    return a.replace(b,c)
def compile_shift():
    f=inspect.getsource(original.simulate)
    f=f[:f.index('    folder = ')] + """    archive,row,previous,loaded,old=seed
    folder=output/args.tag
    folder.mkdir()
    data=loaded[None]
    n=0
""" + f[f.index('    prior_torque='):]
    f=renew(f,'d.ctrl[p.actuator_ids]=prior_torque','d.ctrl[p.actuator_ids]=old')
    f=renew(f,'    layer=rt.CausalMeasurementLayer','    make_layer=lambda:rt.CausalMeasurementLayer')
    f=renew(f,'    sensor=RobotCuffSensor(p, layer.case)','    sensor=None')
    f=renew(f,"    sample(previous['receipt_index'])","""    # The prior TRACK is a loaded-fork precondition; restored once.
    sample(previous['receipt_index']-1)
    assert not violation()
    d.ctrl[p.actuator_ids]=prior_torque
    p.last_joint_torque=prior_torque.copy()
    def integrate(who,steps,rec=None):
        for j in range(steps):
            p.step_native()
            sample(who)
            if rec is not None:
                rec['steps']+=1
                rec['end']=d.time
            bad=violation()
            if bad:return bad
    past=previous['receipt_index']
    delay=args.delay
    assert 0<=delay<=20
    assert not integrate(past,20-delay)
    layer=make_layer()
    sensor=RobotCuffSensor(p,layer.case)""")
    f=renew(f,"        p.apply_executable_command(cmd)","""        source_step=len(rows)-1
        planned=d.time
        issued=monotonic_ns()
        active=previous['receipt_index'] if not writes else writes[-1]['id']
        failure=integrate(active,delay,writes[-1] if writes else None)
        if failure:break
        assert len(rows)-1==20+20*tick and abs(d.time-planned-delay*.00025)<1.e-10
        if writes:assert writes[-1]['steps']==20
        p.apply_executable_command(cmd)""")
    f=renew(f,"        np.testing.assert_allclose(mapped,-reaction,rtol=0,atol=1e-7)","""        if delay==0:np.testing.assert_allclose(mapped,-reaction,rtol=0,atol=1e-7)
        np.testing.assert_allclose(measured,sensor_loads[source_step],rtol=0,atol=1e-7)""")
    f=renew(f,'rec=dict(id=recid,source=',"rec=dict(id=recid,sample_step=source_step,issued=issued,source=")
    f=f[:f.index('        for _ in range(20):')]+"""        rec['end']=d.time
        run=20-delay if tick+1<round(args.window/.005) else 20
        failure=integrate(recid,run,rec)
        if failure:break
""" + f[f.index('    a=np.stack(rows)'):]
    f=renew(f,'trigger=a[0,0]','trigger=a[20,0]')
    f=renew(f,"servo_sha256=hashlib.sha256((root/'runtime/robot_stop.py').read_bytes()).hexdigest()","servo_sha256=servo_hash")
    f=renew(f,'total_steps=len(rows)-1','total_steps=len(rows)-21,delay_steps=delay,prior_steps=20,trigger_at=row["task_elapsed_s"]+.005')
    (out/'servo_shifted.txt').write_text(f)
    env=dict(original.simulate.__globals__,output=out)
    exec(compile(f,'<A5 current input phase>','exec'),env)
    return env
def case(env,label,beta,delay,window):
    name=label.replace(':','_')+'_d'+str(delay)+'_b'+str(int(10*beta))
    seed=release(label)
    cls,h=applied(beta)
    env.update(RobotStop=cls,STOP_BETA=beta,seed=seed,servo_hash=h)
    env['simulate'](types.SimpleNamespace(tag=name,window=window,delay=delay))
    folder=out/name
    meta=read(folder/'trial.json');n=np.load(folder/'native.npz')
    t=n['time'];a=meta['writes'];assert len(a)>0 and a[0]['id']==meta['prior']['receipt_index']+1
    assert np.all(n['receipt'][1:21]==a[0]['id']-1) and np.array_equal(n['torque'][20],meta['prior']['applied_torque_nm'])
    # Validation-only fresh evidence for the reached fork, never used by servo.
    _,row,previous,ref=prior(label)
    q=np.r_[t[20],n['wrench'][20],n['human_q'][20],n['human_v'][20],n['human_a'][20]]
    err=max(np.max(abs(q-ref[:13])),np.max(abs(n['robot_q'][20]-row['robot_q_rad'])),np.max(abs(n['robot_v'][20]-row['robot_dq_rad_s'])))
    assert err<2.e-8 and previous['receipt_index']==a[0]['id']-1,(label,err,previous['receipt_index'],a[0]['id'])
    start=20
    for j,x in enumerate(a):
        assert 1<=x['steps']<=20 and x['start']==t[start] and x['end']==t[start+x['steps']]
        assert x['source']==x['cuff_time']==t[start-delay] and x['sample_step']==start-delay
        assert np.all(n['receipt'][start+1:start+x['steps']+1]==x['id'])
        assert np.all(n['torque'][start+1:start+x['steps']+1]==x['torque'])
        start+=x['steps']
    assert len(t)==start+1
    try:
        v=assess(folder)
        gate='PASS' if not v['findings'] else '|'.join(v['findings'])
        assert delay==0
    except AssertionError:
        import traceback
        detail=traceback.format_exc()
        (folder/'assessor_refusal.txt').write_text(detail)
        assert delay and "r['source']==r['start']" in detail,detail
        gate='FAIL_SOURCE_NOT_START'
    for k in ['human','robot']:
        q,v,a0=[n[k+'_'+x][20:] for x in ['q','v','a']]
        if k=='human':human_v=motion(q,v,a0,.00025);peak=np.max(abs(a0))
        else:robot_v=motion(q,v,a0,.00025)
    import pickle
    archive=original.pilot.parents[1]/'measurements/sci_full_C3_0/inputs.pkl'
    env=pickle.loads(pickle.loads(archive.read_bytes())[0])['scheduler'].clearance_evaluator.envelope
    cal=env.margins(n['human_q'][20:])['distal_shank_m']
    return dict(verified_source='actual_sensor_at_s',calibrated_shank=np.min(cal),min_at_s=np.argmin(cal)*.00025,
        case=label,delay=delay,beta=beta,trigger=t[20],first_diff=err,
        n=len(t)-21,writes=len(a),refusal=meta['failure'],score=gate,max_ha=peak,min_shank=np.min(n['shank_gap'][20:]),
        human_dwell=human_v['time_to_stay_low_s'],robot_dwell=robot_v['time_to_stay_low_s'],
        hold=sum(x['steps'] for x in a if x['mode']=='EXTERNAL_HOLD')*.00025,first_s=a[0]['source'],effect=a[0]['start'])
if __name__=='__main__':
    env=compile_shift();z=[]
    for label in sys.argv[4:]:
        for delay in map(int,sys.argv[2].split(',')):
            z.append(case(env,label,float(sys.argv[1]),delay,float(sys.argv[3])))
            print(z[-1]);table('delayed',z)
