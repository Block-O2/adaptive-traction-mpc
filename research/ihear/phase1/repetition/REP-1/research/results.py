"""Recompute all scientific denominators, branch checks and aligned raw windows."""
from evaluate import *
from collections import Counter

def common(a,b,k):
    n=S+20*k
    equality(a.x[:n],b.x[:n])
    equality(a.pred[:k],b.pred[:k])
    equality(a.ref[:k+1],b.ref[:k+1])
    assert a.ledger_hash==b.ledger_hash
    # Include T's completion decision. At B the sample is shared and the
    # decision itself already belongs to the selected branch.
    stop=k+int(a.tag[0]=='A')
    assert a.fast[:k]==b.fast[:k] and a.clock[:stop]==b.clock[:stop]
    if stop==k:
        assert a.clock[k]['phase']=='OUTBOUND' and b.clock[k]['phase']=='TRANSITION'
        assert a.t[k]['estimated_state']==b.t[k]['estimated_state']
        assert a.t[k]['observed_acceleration_rad_s2']==b.t[k]['observed_acceleration_rad_s2']
        assert a.t[k]['measured_force_n']==b.t[k]['measured_force_n']
    assert a.meta==b.meta
    for i in range(k+1):
        keys='source_s time_s task_elapsed_s estimated_state observed_acceleration_rad_s2 fast_accel phase measured_force_n measured_moment_nm clearance_m sleeve_gap_m'
        if i<k or a.tag[0]=='A':assert part(a.t[i],keys)==part(b.t[i],keys)
        keys='receipt_index parent command_torque_nm validation_state validation_model_version validation_reference_q_rad validation_reference_dq_rad_s reference_version selected_command_force_total_n selected_command_moment_total_nm lease_sha lease_id task_phase stage1g_reference_acceleration_rad_s2 model_version'
        assert part(a.r[i],keys)==part(b.r[i],keys),(i,keys)
    keys='k source idx phase kind origin digest source_s fork_s'
    assert [part(v,keys) for v in a.plans if int(v['k'])<k]==[part(v,keys) for v in b.plans if int(v['k'])<k]
    exclusions=set('plan_marks solve_ms bat_ns start_ns selection_ns origin_host_ns proof_ms origin_capture_ns'.split())
    def choices(x):
        return [{m:y for m,y in row.items() if m not in exclusions} for row in x.mpc if row['source_s']<x.t[k]['time_s']]
    assert choices(a)==choices(b)
    cand=0
    for filename in ['candidates','schedules']:
        def lines(obj):
            return gzip.decompress((obj.raw/(filename+'.jsonl.gz')).read_bytes()).splitlines()
        left,right=lines(a),lines(b)
        if a.tag[0]=='A':
            assert right[:len(left)]==left
            if filename=='candidates':cand=len(left)
    return dict(left=a.tag,right=b.tag,through_k=k,step=n,physics37_sha=sha(a.x[:n]),same_37=True,
            same_model=True,all_commands_through_ack=2048+k,prediction_windows=k,
            equal_ledger_to_T=a.ledger_hash,equal_control_frames=k,mpc_decisions=len(choices(a)),
            candidate_rows=cand or None,control='PASS',terminal_native_steps_left=a.r[k]['native_steps'],
            terminal_native_steps_right=b.r[k]['native_steps'])

def handover(o):
    a=o.done[0]
    t,b,e=a['k'],a['B'],a['next_k']
    launch=next(row for row in o.entries if row['launch'])
    plan=next(v for v in o.plans if int(v['source'])>=e and v['kind']!='rest')
    move=next(i for i in range(e+1,len(o.r)) if o.r[i]['q_ref_rad']!=o.r[e]['q_ref_rad'])
    command=o.r[move]
    assert command['native_steps']==20 and command['source_step']==S+20*(move-1)
    assert command['effect_step']==S+20*move and o.u[move*20+1,1]==command['receipt_index']
    assert move>int(plan['k'])>int(plan['source'])>e
    events=[]
    def add(name,k,ns,cmd=None,owner=None,first=False,comment=None):
        node=S+k*20
        events.append(dict(tag=o.tag,event=name,k=k,offset_ms=(k-t)*5,sim_s=o.u[k*20,0],
                 global_node=node,first_native_step_1based=node+1 if first else None,
                 first_native_end_s=o.x[node,0] if first else None,host_monotonic_ns=ns,
                 host_from_commit_ms=(int(ns)-a['committed_ns'])/1e6 if ns else None,
                 command=cmd,request=owner,note=comment))
    r=o.r[t]
    add('T_sample',t,o.t[t]['capture'])
    add('last_RETURN_ACK',t,r['ack_ns'],r['receipt_index'],r['lease_id'])
    add('RETURN_all_ready',t,a['ready_ns'])
    add('RETURN_commit',t,a['committed_ns'],r['receipt_index'])
    add('last_RETURN_first_step',t,o.clocks[S+20*t,1],r['receipt_index'],r['lease_id'],True)
    add('next_observation',t+1,o.t[t+1]['capture'])
    add('B_previous_lease_exclusive_end',b,None,owner=a['owner'],comment='integer source boundary')
    for r in o.entries:
        add('OUTBOUND_entry' if r['launch'] else 'support_renewal',r['k'],r['created'],owner=r['idx'])
    add('motion_request',int(plan['source']),plan['issue'],owner=plan['idx'])
    add('motion_takeover',int(plan['k']),o.events[int(plan['k'])]['planned_ns'],owner=plan['idx'],
        comment='end of plan selection within this cell')
    add('first_changed_command',move-1,o.events[move-1]['candidate_ns'],command['receipt_index'],command['lease_id'])
    add('first_changed_ACK',move,command['ack_ns'],command['receipt_index'],command['lease_id'])
    add('first_changed_effect',move,o.clocks[S+20*move,1],command['receipt_index'],command['lease_id'],True)
    out=[]
    for i in range(20*(t-40),20*(move+40)+1):
        k=i//20
        z=o.u[i]
        j=(z[29:31]-o.u[i-1,29:31])/NATIVE
        stamp=int(z[1])-2048
        rec=o.r[stamp]
        l=o.events[k]
        row=dict(tag=o.tag,native_step=S+i,k=k,time_s=z[0],offset_ms=(i-20*t)*.25,
                 pos_interval='end_node',next_rep=l['rep'],next_phase='TRANSITION' if l['transition']=='True' else l['phase'],
                 applied_command=int(z[1]),applied_owner=rec['lease_id'],applied_phase=rec['task_phase'],
                 source_owner=l['owner'],source_plan=int(l['source_plan']),command_next=l['index'],
                 force_N=norm(z[31:34]),moment_Nm=norm(z[34:37]),min_gap_mm=min(z[2:7])*1000)
        used=np.array(rec['q_ref_rad']+rec['dq_ref_rad_s']+rec['stage1g_reference_acceleration_rad_s2'])
        for h,name in enumerate(['hip','knee']):
            for d,unit in enumerate(['deg','deg_s','deg_s2']):
                y=2*d+h
                row[name+'_'+unit]=np.degrees(z[25+y])
                row[name+'_ref_'+unit]=np.degrees(o.ref[k,y])
                row[name+'_applied_ref_'+unit]=np.degrees(used[y])
            row[name+'_jerk_deg_s3']=np.degrees(j[h])
            row[name+'_error_deg']=np.degrees(z[25+h]-o.ref[k,h])
            row[name+'_applied_error_deg']=np.degrees(z[25+h]-used[h])
        row.update({'tau'+str(h+1)+'_Nm':val for h,val in enumerate(z[7:13])})
        out.append(row)
    diagnostics=[]
    for name,k in [('T',t),('next',t+1),('B',b),('entry',e),('first_effect',move)]:
        v=o.t[k]
        ref=o.ref[k]
        d=dict(tag=o.tag,event=name,k=k,sim_s=v['time_s'],offset_ms=(k-t)*5,entry_delay_ms=(e-t)*5,
               first_effect_delay_ms=(move-t)*5,force_N=norm(v['measured_force_n']),moment_Nm=norm(v['measured_moment_nm']))
        for h,label in enumerate(['hip','knee']):
            for key,y in [('q_deg',o.states[k,h]),('v_deg_s',o.states[k,h+2]),('a_deg_s2',o.states[k,h+4]),
                          ('est_q_deg',v['estimated_state'][h]),('est_v_deg_s',v['estimated_state'][2+h]),
                          ('slow_deg_s2',v['observed_acceleration_rad_s2'][h]),('fast_deg_s2',v['fast_accel'][h]),
                          ('ref_deg',ref[h]),('ref_deg_s',ref[2+h]),('ref_deg_s2',ref[4+h])]:
                d[label+'_'+key]=np.degrees(y)
        diagnostics.append(d)
    windows=[o.metrics(label,i,j) for label,i,j in [
        ('T_pm200',t-40,t+40),('T_to_entry',t,e),('T_to_first_effect',t,move),
        ('entry_pm200',e-40,e+40),('first_effect_pm200',move-40,move+40),
        ('entry_to_first_effect',e,move),('T_first_200',t,t+40)]]
    return events,out,diagnostics,windows

def process(suffix):
    a,b,c=[Run(k+suffix) for k in 'ABC']
    verdict=read(Path('checks')/a.tag/'verdict.json')
    assert (verdict['fields'],verdict['passed'],verdict['sha'])==(47,18,a.evidence['physics_sha'])
    t,bound=b.done[0]['k'],b.done[0]['B']
    assert t==c.done[0]['k'] and bound==c.done[0]['B']
    same=[common(a,b,t),common(a,c,t),common(b,c,bound)]
    first_diff=int(np.flatnonzero(np.any(b.x!=c.x[:len(b.x)],axis=1))[0])+1
    same[-1]['first_differing_native_step_1based']=first_diff
    assert first_diff>S+bound*20
    # All phase-proof evidence in A must match R1 in both branches.
    if (a.p/'phase_evidence.json').exists():
        qa,qb,qc=(read(x.p/'phase_evidence.json') for x in (a,b,c))
        assert qa[0]==qb[0]==qc[0]
        dwell=[dict(tag=o.tag,rep=item['rep'],samples=len(item['dwell']),
            credited_s=sum(r['credited_s'] for r in item['dwell']),arrivals=len(item['arrival']),
            passed=sum(r['credited_s'] for r in item['dwell'])+1e-12>=.5)
            for o,q in zip((a,b,c),(qa,qb,qc)) for item in q]
        assert len(dwell)==5 and all(x['passed'] for x in dwell)
        save('dwell'+suffix,dwell)
    save('common'+suffix,same)
    rep=[];phases=[];costs=[];events=[];diag=[];windows=[];steps=[]
    for o in [a,b,c]:
        parts=[o.cost('startup',0,S)]
        for idx,(l,h,r,end) in enumerate(o.parts,1):
            rep.append(o.rep_metrics(idx))
            for name,i,j in [('OUTBOUND',l,h),('HOLD',h,r),('RETURN',r,end)]:
                phases.append(dict(**o.metrics(name,i,j),rep=idx))
            parts.append(o.cost('R'+str(idx),S+l*20,S+end*20))
            if idx<len(o.parts):
                parts.append(o.cost('transition',S+end*20,S+o.parts[idx][0]*20))
        whole=o.cost('session',0,len(o.x))
        assert all(x['to_step']==y['from_step'] for x,y in zip(parts,parts[1:]))
        for field in ['duration_s','JF_Ns','JM_Nms','JF_post_Ns','JM_post_Nms','n']:
            assert abs(sum(row[field] for row in parts)-whole[field])<1e-9
        costs+=parts+[whole]
        if len(o.parts)>1:
            e,s,d,m=handover(o)
            events+=e;steps+=s;diag+=d;windows+=m
        print(o.tag,whole)
    assert abs(rep[0]['JF_Ns']-854.4376752720724)<1e-9
    for name,items in [('repetitions',rep),('phases',phases),('costs',costs),('events',events),('boundary',diag),
                       ('windows',windows),('native_window',steps)]:
        save(name+suffix,items)
    for state in [b,c]:
        # Reference progress is the projection onto the actual phase direction.
        # Retain the original order, flat segments, outliers and dwell intervals.
        work=[]
        for i,(l,h,r,end) in enumerate(state.parts,1):
            for phase,start,stop in [('OUTBOUND',l,h),('HOLD',h,r),('RETURN',r,end)]:
                v=state.ref[start:stop+1,:2]
                delta=v[-1]-v[0]
                for k in range(start,stop):
                    z=state.u[k*20]
                    q=state.ref[k,:2]
                    progress=(q-v[0])@delta/(delta@delta) if phase!='HOLD' else None
                    work.append(dict(tag=state.tag,rep=i,k=k,phase=phase,time_s=z[0],rep_s=(k-l)*.005,
                        phase_s=(k-start)*.005,progress=progress,hip_deg=np.degrees(z[25]),knee_deg=np.degrees(z[26]),
                        hip_ref_deg=np.degrees(q[0]),knee_ref_deg=np.degrees(q[1]),force_N=norm(z[31:34]),moment_Nm=norm(z[34:37]),
                        error_deg=norm(np.degrees(q-z[25:27]))))
        save(state.tag+'_aligned',work)
    return a,b,c

if __name__=='__main__':
    process(sys.argv[1] if len(sys.argv)>1 else '03')

