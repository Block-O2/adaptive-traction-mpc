"""Replicate the scientific checks across revisions, including early stops and equal windows."""
from evaluate import *

def repeat(group):
    old,new=[Path('runs')/(group+s) for s in ('02','03')]
    y=body(new)
    equality(body(old),y)
    x=np.load(new/'prediction.npz')['data']
    equality(np.load(old/'prediction.npz')['data'],x)
    for f in ('D_EVENTS.json','prewrite.json','identifier_off.json','rep_config.json'):
        assert read(old/f)==read(new/f),f
    assert rows(old/'clock.csv')==rows(new/'clock.csv')
    def project(p):
        receipt=read(p/'receipts.json')
        return [part(x,'receipt_index parent native_steps command_torque_nm validation_state validation_model_version q_ref_rad dq_ref_rad_s stage1g_reference_acceleration_rad_s2 lease_id lease_sha task_phase') for x in receipt]
    a,b=project(old),project(new)
    assert a==b
    def plans(p):
        return [part(x,'idx k phase source kind origin digest fork_s') for x in rows(p/'plans.csv')]
    assert plans(old)==plans(new)
    for f in ('candidates','schedules'):
        def load(p):return gzip.decompress((Path('raw')/p.name/(f+'.jsonl.gz')).read_bytes())
        assert load(old)==load(new)
    return dict(old=old.name,current=new.name,steps=len(y),physics_sha256=sha(y),physics37_exact=True,
                plans=len(plans(new)),predicted=len(x),response_windows_exact=True,task_receipts=len(a),
                receipt_and_plan_fields_exact=True,candidates_and_schedules_exact=True,phase_decisions_exact=True,
                guard_exact=True)

def cost_of_failure(tag):
    p=Path('runs')/tag
    y=body(p)
    first=read(p/'first_error.json')
    status=read(p/'shutdown.json')
    assert first==status['first'] and first['step']==len(y) and first['issued']==0
    with gzip.open(p/'native/runtime_artifacts.json.gz','rt') as h:a=json.load(h)
    zero=a['trace'][0]
    r=a['wall_physics']['command_receipts']
    assert sum(v['native_steps'] for v in r)==len(y)
    assert r[-1]['native_steps']==19 and np.array_equal(y[:,1],np.arange(len(y))//20)
    v=np.vstack([zero['cuff_force_world_n']+zero['cuff_moment_world_nm'],y[:,31:37]])
    task=len(y)>S
    z=rows(p/('latency.csv' if task else 'front.csv'))[-1]
    assert int(z['port_rc'])==4 and not z['available_ns']
    result=[]
    for label,a,b in [('startup',0,min(len(y),S)),('partial_R1',S,len(y)),('failure_prefix',0,len(y))]:
        if b<=a:continue
        f=norm(v[a:b+1,:3]);m=norm(v[a:b+1,3:])
        result.append(dict(tag=tag,part=label,from_step=a,to_step=b,duration_s=(b-a)*NATIVE,
            JF_Ns=np.trapezoid(f,dx=NATIVE),JM_Nms=np.trapezoid(m,dx=NATIVE),Fpeak_N=f.max(),Mpeak_Nm=m.max(),
            first=first['message'],writer_late_ms=(int(z['writer_ns'])-int(z['deadline_ns' if task else 'deadline']))/1e6,
            global_i=len(y)//20,task_k=z.get('k'),unwritten_next=len(y)//20+1,
            last_step=len(y),unknown=status['unknown'],new_steps=status['new_steps']))
    return result

def aligned(tag,suffix):
    out=[]
    p=Path('runs')/tag
    y=body(p)
    ev=[x for x in rows(Path('tables/events'+suffix+'.csv')) if x['tag']==tag]
    m=next(int(x['global_node']) for x in ev if x['event']=='first_changed_effect')
    for length in [200,500]:
        end=m+length*4
        a=y[m-1:end]
        assert len(a)==length*4+1
        j=np.diff(np.degrees(a[:,29:31]),axis=0)/NATIVE
        u=norm(a[:,31:34]);v=norm(a[:,34:37])
        out.append(dict(tag=tag,after_effect_ms=length,start_node=m,end_node=end,JF_Ns=np.trapezoid(u,dx=NATIVE),
            JM_Nms=np.trapezoid(v,dx=NATIVE),F_peak_N=u.max(),M_peak_Nm=v.max(),
            jerk_rms_deg_s3=np.sqrt(np.mean(j**2)),jerk_peak_deg_s3=abs(j).max(),
            peak_offset_ms=(np.argmax(abs(j))//2+1)/4,F_rate_peak_N_s=norm(np.diff(a[:,31:34],axis=0)).max()/NATIVE,
            max_delta_Nm=abs(np.diff(a[:,7:13],axis=0)).max()))
    return out

def timing(tag):
    p=Path('runs')/tag
    ll=rows(p/'latency.csv')
    q=read(p/'repetitions.json')[0]
    i=q['next_k']
    row=ll[i]
    def dt(i,j):return (int(row[i])-int(row[j]))/1e6 if row.get(i) and row.get(j) else None
    term=q['k']
    u=ll[term:i+13]
    no_wait=not any(r.get('science_wait_start_ns') for r in u)
    assert no_wait
    return dict(tag=tag,k=i,ready_ms=dt('candidate_ns','begin_ns'),dispatch_ms=dt('dispatch_ns','begin_ns'),
            clock_switch_ms=dt('handover_end_ns','handover_start_ns'),
            V_minus_D_ms=dt('available_ns','deadline_ns') if tag.startswith('diagnostic') else None,
            through_effect_no_worker_wait=no_wait,other_science_waits=sum(bool(y.get('science_wait_start_ns')) for y in ll),
            max_capture_gap_ms=max(np.diff([int(y['source_ns']) for y in u]))/1e6,
            rss_KiB=read(p/'observer.json')['child_usage']['ru_maxrss'])

if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    save('repeatability',[repeat(g) for g in 'ABC'])
    save('failure_costs',[r for tag in ('enforce02','enforce03') for r in cost_of_failure(tag)])
    save('matched_effect03',[r for tag in ('B03','C03') for r in aligned(tag,'03')])
    save('entry_timing',[timing(g+s) for s in ('02','03') for g in ('B','C','diagnostic')])
    print('PASS')
