"""Fault probes on the same guards and v2 header as closed loop. No physical step."""
import json, csv, sys, gzip, pickle
from types import SimpleNamespace as Box
from dataclasses import replace
from pathlib import Path
import numpy as np
import task_core, rep_grid as grid
import admission, planner, upper, repetition, lab
from task_cpp_bridge import reason

rows=[]
def rejects(case,expected,call):
    try: call()
    except (ValueError, RuntimeError) as ex:
        assert str(ex)==expected,(case,expected,str(ex))
        rows.append(dict(test=case,expected=expected,observed=str(ex),result='PASS'))
    else: raise AssertionError(case+' not rejected')

def header(k,r,start,end,total,wait,phase,ts):
    i=40960+20*k
    # Synthetic 1-slot lease, never submitted. C++ code tests the grid only.
    return (2,ts,.005,0.,True,k,2048+k,i,i,i+20,351,3*(r-1)+phase,True,
            r,start,end,total,wait,phase,k,2048+k,ts)

def stress(length,wait,gap):
    count=30
    capacity=grid.capacity(count,wait)
    ts=grid.timestamps(capacity)
    k=0
    for rep in range(1,count+1):
        start=k
        end=k+length
        while k<end+(gap+wait if rep<count else 0):
            ph=0 if k-start<1137 else 1 if k-start<1238 else 2
            terminal=end if k>=end else -1
            grid.verify_tick(40960+20*k,k,ts,ts[k],k-1)
            assert grid.local_time(k,start,ts[k],ts[start],ts)>=0
            grid.validate_index(k,rep,start,terminal,count,wait,ph,3*(rep-1)+ph,2048+k,40960+20*k)
            assert task_core.verify_grid(header(k,rep,start,terminal,count,wait,ph,ts[k]))
            k+=1
    step=40960+20*k
    return dict(physical=False,rounds=count,transitions=29,task_ticks=length,gap_ticks=gap+wait,
                valid_headers=k,last_global_step=step,last_command=step//20,capacity=capacity,
                duration_s=step*.00025,error_s=ts[k]-step*.00025,history_bytes=(capacity+1)*20*(65+3)*8)

def main(tag):
    admission.bind_grid(40960)
    p=Path('runs')/tag
    with gzip.open(p/'inputs.pkl.gz','rb') as h:xs=pickle.load(h)
    x=next(z for z in xs if z.grid[2]>=0)
    q=x.plan
    k=x.f.k
    r=lab.jet(q.x(k))
    rec=json.loads((p/'receipts.json').read_bytes())[k+1]
    cmd=Box(joint_torque_command_nm=np.array(rec['command_torque_nm']),
            unclipped_joint_torque_nm=np.array(rec['command_torque_nm']),
            force_total_n=np.array(rec['selected_command_force_total_n']),
            moment_total_nm=np.array(rec['selected_command_moment_total_nm']))
    a=admission.Permit(x.parent,x.step,x.step+20,q.lease,cmd,r.tobytes(),admission.signature(cmd),q,x.phase)
    s=admission.Slot()
    s.publish(a)
    s.take(a.parent,a.effect,cmd,r,x.phase)
    rejects('wrong ACK','ACK',lambda:s.confirm(a.parent,a.parent))
    rejects('publish before ACK','SLOT',lambda:s.publish(a))
    s.confirm(a.parent,a.parent+1)
    rejects('duplicate ACK','ACK',lambda:s.confirm(a.parent,a.parent+1))
    rejects('recycle command','SLOT',lambda:s.publish(a))
    s.revoke()
    rejects('publish after revocation','SLOT',lambda:s.publish(replace(a,parent=a.parent+1)))
    rejects('consume after revocation','REVOKED_OR_EMPTY',lambda:s.take(a.parent,a.effect,cmd,r,x.phase))
    rejects('wrong parent','PARENT',lambda:a.check(a.parent-1,a.effect,cmd,r,x.phase))
    rejects('stale command','EXPIRED',lambda:a.check(a.parent,a.effect+20,cmd,r,x.phase))
    rejects('changed command','MUTATED',lambda:a.check(a.parent,a.effect,Box(**vars(cmd)),r,x.phase))
    for j in range(3):
        ref=r.copy()
        ref[j,1]+=1e-9
        rejects('reference component '+str(j),'BOTTOM_C2',lambda:repetition.seam(r,ref))
    rejects('receipt reference','REFERENCE',lambda:a.check(a.parent,a.effect,cmd,ref,x.phase))
    expired=replace(a,source=q.lease.end,effect=q.lease.end+20)
    rejects('lease end excluded','EXPIRED',lambda:expired.check(x.parent,expired.effect,cmd,r,x.phase))
    # Keep a legal half-open source cell, but make the activation exactly 100ms old.
    v=replace(q,source=k+1-20)
    aged=replace(a,plan=v)
    rejects('plan age 100ms','AGE',lambda:aged.check(x.parent,a.effect,cmd,r,x.phase))
    job=Box(z={'token':{'rep':1,'request':241}},idx=241,f=Box(rep=1),sha='old')
    answer=dict(pid=15,token=job.z['token'],input_sha='old')
    repetition.check_discard(job,answer,15)
    rejects('return discard wrong hash','WRONG_RETURN_DISCARD',
            lambda:repetition.check_discard(job,dict(answer,input_sha='new'),15))
    u=planner.Pipeline(Box(pending=None),q)
    u.rep=2
    rejects('late response receive','OLD_REPETITION',lambda:u.collect(job,0))
    rejects('late response activate','OLD_REPETITION',lambda:u.advance(job))
    d=Box(discard=job,boundary=2397,up=Box(proc=Box(link=Box(try_recv=lambda:None))))
    rejects('missing discard at B','RETURN_RESPONSE_LATE',lambda:repetition.drain(d,Box(k=2397)))
    stamps=grid.timestamps(181450)
    for diff in [-1,1]:
        rejects('native step shift '+str(diff),'SAMPLE_GRID',
                lambda:grid.verify_tick(x.step+diff,k,stamps,x.f.t,k-1))
    rejects('duplicate sample','SAMPLE_GRID',lambda:grid.verify_tick(x.step,k,stamps,x.f.t,k))
    rejects('stale timestamp','SAMPLE_GRID',lambda:grid.verify_tick(x.step,k,stamps,x.f.t-.00025,k-1))
    rejects('wrong local origin','LOCAL_CLOCK',lambda:grid.local_time(2500,2397,stamps[2500],stamps[2396],stamps))
    rejects('local timeout','TASK_LIMIT',lambda:grid.validate_index(6000,1,0,-1,2,0,2,2,8048,160960))
    rejects('overlong bridge','TRANSITION_LIMIT',lambda:grid.validate_index(2404,1,0,2394,2,0,2,2,4452,89040))
    assert reason(x) is None
    rejects('Python wrong parent','REP_GRID',lambda:reason(Box(**dict(vars(x),parent=1))))
    h=header(2397,2,2397,-1,2,0,0,stamps[2397])
    assert task_core.verify_grid(h)
    for idx,val,why in [(5,12010,'REP_GRID'),(6,4444,'PARENT_PHASE'),(7,88899,'PARENT_PHASE'),
                        (10,352,'PARENT_PHASE'),(11,0,'PARENT_PHASE'),(13,3,'REP_GRID'),
                        (14,0,'REP_GRID'),(15,2396,'LOCAL_CLOCK'),(19,2350,'LEASE_TIME'),
                        (20,4444,'PARENT_PHASE'),(21,stamps[2396],'LEASE_TIME'),(5,2397.5,'GRID_TYPE')]:
        bad=list(h);bad[idx]=val
        rejects('C++ header '+str(idx)+'='+str(val),why,lambda:task_core.verify_grid(tuple(bad)))
    first=next(i for i in range(len(stamps)) if abs(stamps[i]-(40960+20*i)*.00025)>=1e-10)
    assert first*20+40960==160020
    stressors=[stress(2394,w,3) for w in (0,40)]+[stress(5999,40,10)]
    with open('tables/faults.csv','w',newline='') as f:
        writer=csv.DictWriter(f,rows[0])
        writer.writeheader()
        writer.writerows(rows)
    verdict=dict(result='PASS',negative_cases=len(rows),first_legacy_failure_step=160020,
                 first_legacy_error_s=stamps[first]-160020*.00025,stress=stressors)
    Path('checks/boundaries.json').write_text(json.dumps(verdict,indent=2))
    print(verdict)

if __name__=='__main__':main(sys.argv[1])
