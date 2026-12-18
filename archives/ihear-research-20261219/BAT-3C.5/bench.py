"""Paired causal frames. No actual actuator. Rebuild the same prior context per arm."""
from policy import *
from revised import Lean,launch,qualify,finish
from samples import archive,restore,cmd,match,prep
import random,backup,itertools

def split_update(m,o,it,last):
    return m.update(sample_timestamp_s=o.sample_timestamp_s,estimated_dq_rad_s=o.as_array()[2:],
        cuff_force_world_n=it.measured_force_world_n,cuff_moment_world_nm=it.measured_moment_world_nm,
        interface_translation_human_m=it.displacement_human_m,interface_velocity_human_m_s=it.velocity_human_m_s,
        interface_rotation_human_rad=it.rotation_error_human_rad,interface_angular_velocity_human_rad_s=it.angular_velocity_human_rad_s,
        command_wrench_world=np.r_[last.f,last.m],robot_joint_torque_command_nm=last.tau)

def observer_before(F,V,k):
    obs=InterfaceAwareHumanStateObserver()
    obs._last=F[k-1].it
    monitor=rt.SplitAccelerationMonitorV1()
    for i in range(k-5,k):split_update(monitor,F[i].obs,F[i].it,cmd(V[i-1,6:21]))
    return obs,monitor,rt.HumanMotionAccelerationAuthorityV1(spec.task_joint_acceleration_limit_rad_s2)

def task_inputs(J,F,V,picks):
    states={}
    t=study.Task()
    for k in range(max(picks)+1):
        p=J[k//10].base if k//10<len(J) else J[-1].plan
        if k in picks:states[k]=copy.deepcopy(t)
        t.read(F[k],p)
        t.last=(p,k,V[max(0,k-1),:6].reshape(3,2),V[k,:6].reshape(3,2))
        if (k+1)%10==0 and p.phase is not J[k//10].phase:t.evidence=None
    return states

def bench():
    J,B,V=archive()
    F=frames()
    fb=Feedback()
    # Exclude phase-lag inputs from cost pairs. They have different job sources or no matching path.
    edges=[10,80,500,980,990,1000,1120,1130,1150,1160,1180,1200,1220,1240,1250,1330,1520,1800,2240,2360,2370,2380]
    picks=[b-1 for b in edges]+[k for k in (3,51,81,176,305,496,677,835,993,1066,1124,1153,1185,1216,1253,1335,1526,1806,2226,2315,2375,2384)]
    full='full' in sys.argv
    if full:picks[picks.index(3)]=6
    states=task_inputs(J,F,V,picks)
    proc=Process('matched_full' if full else 'matched')
    rng=random.Random(351035)
    orders={k:rng.sample(list(itertools.permutations(range(3))),6) for k in picks}
    rows=[]
    bk=backup.Backup()
    live=bk.live
    try:
        for block in range(-1,6):
            rng.shuffle(picks)
            for k in picks:
                u=J[k//10] if k//10<len(J) else None
                edge=k%10==9
                f=F[k];p=u.base if u else J[-1].plan;cur=cmd(V[k,6:21]);src=max(0,k-1)
                prev=V[src,:6].reshape(3,2)
                for order,arm in enumerate(orders[k][block]):
                    restore(fb,F,V,k)
                    t=copy.deepcopy(states[k])
                    bk.live=live
                    g=(Gate,Historical,Lean)[arm](p)
                    j=None;q=p
                    spans={}
                    if edge:
                        proc.counter=u.idx-1
                        a=mark()
                        if arm==2:j=launch(proc,p,F[u.f.k],u.b,u.phase,u.evidence,a[0])
                        else:
                            j=prep(proc,u,F)
                            begin(proc,j)
                        b=mark()
                        if not j.rest:
                            if not select.select([proc.link.sock],[],[],5.)[0]:raise TimeoutError
                            d=mark()
                            if not receive(proc,j):raise ValueError('NO_PACKET')
                            e=mark()
                            def work(m):return tuple(m[x] for x in (0,1,3,5,6,7))
                            spans.update(worker=(work(j.ans['start']),work(j.ans['finish'])),
                                search=tuple(map(work,j.plan.row['plan_marks'])),wait_ipc=(b,d),receive=(d,e))
                        else:
                            d=e=b
                            spans['rest_review']=(a,b)
                        if arm==2:qualify(j)
                        h=mark()
                        spans['upper_elapsed']=(a,h)
                        spans['upper_active']=(np.zeros(6,int),np.subtract(b,a)+np.subtract(h,d))
                        spans['upper_static']=(d,h) if not j.rest else (a,h)
                        q=j.plan
                    if full:
                        obs,mon,auth=observer_before(F,V,k)
                        first=mark()
                        o,it=obs.update(f.meas,mo,human_model_version='belief_351')
                        split=split_update(mon,o,it,fb.pre)
                        if auth.evaluate(split).violation or not split.fast_motion_valid or not split.human_motion_valid:
                            raise ValueError('MOTION_AUTHORITY')
                        f=replace(f,obs=o,it=it,fast=split.fast_motion_acceleration_rad_s2,
                                  slow=split.human_motion_acceleration_rad_s2)
                    m0=mark()
                    phase=t.read(f,p)
                    m1=mark()
                    n=100000000000+k*H
                    if arm==2:ref,s=g.open(f,cur,j,k,F[k-1])
                    else:
                        ref=jet(p.x(k))
                        s=g.start(f,cur,ref,n,n+300000,j)
                    m2=mark()
                    tau=bk.prepare((f.meas,f.meas,f.t,200,60),s)
                    m3=mark()
                    valid=context(f,p)
                    m4=mark()
                    c=fb.calc(f,p.s.candidate,ref)
                    m5=mark()
                    y,z=pred.fused((f.current(),fb.pre,cur,c))
                    m6=mark()
                    dyn=not edge or reserve(y.v,y.a,j.nxt if arm==2 else jet(q.x(k+1)))
                    ok=valid and dyn and phase is q.phase
                    phase_ok=p.phase is q.phase or j.evidence is not None and j.evidence<=j.f.k and phase is q.phase
                    m7=mark()
                    label=finish(g,p,q,j,s,c,ok,phase_ok,tau)
                    m8=mark()
                    stopped=bk.resolve(g)
                    # Same history accounting as the file replay, recording the current interval only.
                    t.last=(p,k,prev,ref)
                    fb.h.reference_motion_history.validate_at_apply(prev[0],prev[1],spec.task_joint_acceleration_limit_rad_s2)
                    fb.commit(cur,F[src].t,f.t,prev)
                    m9=mark()
                    if full:
                        spans.update(observer_split=(first,m0),complete=(first,m9))
                        assert np.array_equal(f.obs.as_array(),F[k].obs.as_array())
                        assert np.array_equal(f.fast,F[k].fast) and np.array_equal(f.slow,F[k].slow)
                    assert valid and dyn and phase is q.phase and np.array_equal(vec(c),V[k,21:36])
                    assert np.array_equal(np.r_[y.a,z.a],V[k,36:40])
                    assert stopped==(label=='STOP')
                    want='STOP' if arm==0 and check_age(p,q,k)!='OK' else 'TRACK'
                    assert label==want,(arm,k,label,want)
                    if j:
                        close_job(proc,j)
                        match(u,j)
                    spans.update(task=(m0,m1),source=(m1,m2),backup=(m2,m3),context=(m3,m4),
                        feedback=(m4,m5),predict=(m5,m6),reserve=(m6,m7),slot=(m7,m8),post=(m8,m9),
                        lower=(m1,m8),fast=(m0,m9),cross_check=(m6,m8))
                    spans['main_active']=(np.zeros(6,int),np.subtract(m9,m0)+(spans['upper_active'][1] if edge else 0))
                    for name,(l,r) in spans.items():
                        rows.append(dict(block=block,k=k,target=k+1,edge=edge,kind=q.kind,phase=q.phase.value,
                            arm=arm,order=order,label=label,module=name,t0=l[0],end=r[0],**span(l,r)))
            print('block',block,len(rows))
    finally:
        if rows:put('raw/full.csv' if full else 'raw/paired.csv',rows)
        proc.close()

if __name__=='__main__':bench()
