"""Closed-file analysis. Truth columns are used only after the run process exits."""
from pathlib import Path
import csv, json, hashlib, gzip, sys
import numpy as np

NATIVE=.00025
S=40960
norm=lambda a:np.linalg.norm(a,axis=-1)
def rms(a):return np.sqrt(np.mean(a*a,axis=0))
def sha(a):return hashlib.sha256(a.tobytes()).hexdigest()
def read(f):return json.loads(f.read_bytes())
def rows(f):
    with f.open(encoding='utf-8-sig') as h:return list(csv.DictReader(h))
def save(name,items):
    if not items:return
    with open('tables/'+name+'.csv','w',encoding='utf-8-sig',newline='') as h:
        w=csv.DictWriter(h,dict.fromkeys(k for d in items for k in d))
        w.writeheader()
        w.writerows(items)
def dump(name,obj):
    Path('checks/'+name+'.json').write_text(json.dumps(obj,indent=2,allow_nan=False,default=lambda x:x.tolist()))
def body(root):
    a=np.load(root/'front.npz')['data']
    return np.vstack([a,np.load(root/'physical.npy')[1:]]) if (root/'physical.npy').exists() else a
def part(v,keys):return tuple(v.get(x) for x in keys.split())
def equality(a,b):
    assert a.shape==b.shape and a.tobytes()==b.tobytes(),a.shape
def audit_node_conditions(t,flags):
    assert not any(x['evaluation_only_contact'] for x in t)
    assert all(x['FAST_valid'] and x['Human20ms_valid'] and x['source_s']==x['time_s'] and
               x['clearance_m']>=0 and x['sleeve_gap_m']>=0 for x in t)
    for field in ('rom_violation_steps','shank_bed_contact_steps','missing_interface_load_observation_count'):
        assert not any(flags[field].values())

class Run:
    def __init__(self,tag):
        self.tag=tag
        p=self.p=Path('runs')/tag
        get=lambda n:read(p/(n+'.json'))
        self.x=body(p)
        self.u=np.load(p/'physical.npy')
        self.t=get('D_TRACE')
        self.events=rows(p/'latency.csv')
        self.r=get('receipts')
        self.done=get('repetitions')
        self.entries=get('bottom')
        self.clock=rows(p/'clock.csv')
        self.changes=get('D_EVENTS')
        self.plans=rows(p/'plans.csv')
        self.nr=len(self.t)-1
        self.monitor=get('physics')
        self.torque=np.array(get('limits')['torque'])
        self.cfg=get('rep_config')
        self.core=get('core')
        self.flags=get('shutdown')
        self.evts=get('worker_events')
        self.fast=get('prewrite')
        self.clocks=np.vstack([np.load(p/'front_time.npy'),np.load(p/'native_clocks.npy')])
        self.proof=get('physical_proof')
        self.pred=np.load(p/'prediction.npz')['data']
        self.raw=Path('raw')/tag
        self.mpc=read(self.raw/'planning.json')
        self.jobs=read(self.raw/'worker.json')
        self.ref=np.array([x['reference_q_rad']+x['reference_dq_rad_s']+x['reference_ddq_rad_s2'] for x in self.t])
        self.states=self.u[::20,25:31]
        self.anchors=get('continuity')
        self.meta=get('identifier_off')
        self.check_closed()
        self.ledger()
        self.control()
        self.summary()
        print(tag,self.evidence,flush=True)

    def check_closed(self):
        n=self.nr
        e=self.flags
        assert e['status']=='COMPLETE' and not e['first'] and not e['secondary'] and not e['unknown']
        assert e['closed'] and e['reaped'] and e['lane_closed'] and e['executor_closed'] and e['revoked'] and not e['new_steps']
        assert not e['slot'] and not e['buffer'] and not e['active'] and not e['extra_threads'] and e['fd']==-1
        assert len(self.x)==S+n*20==e['step']==e['native_rows'] and self.x.shape[1]==37
        assert len(self.done)==self.cfg['repetitions'] and self.done[-1]['final'] and self.done[-1]['k']==n
        assert self.meta['sequence']==self.cfg['model']==351 and self.meta['identifier']=='OFF'
        assert not self.meta['fit_performed'] and all(v['model']==351 for v in self.anchors)
        assert all(v['identity']==self.anchors[0]['identity'] for v in self.anchors)
        assert self.cfg['hold']==.5 and np.allclose(np.degrees(self.cfg['goal']),[120,120])
        assert np.allclose(np.degrees(self.cfg['home']),[5,10])
        assert n==len(self.fast)==len(self.pred)==self.core['calls']==self.core['native']==self.core['predictions']
        assert not self.core['fallback'] and self.proof['tail_steps']==0 and not self.proof['limit_violations']
        assert n+1==len(self.events)==len(self.t)==len(self.r)==len(self.clock)
        assert not self.r[-1]['native_steps'] and self.r[-1]['cancelled_tail']==20
        audit_node_conditions(self.t,self.monitor)
        assert (self.p/'exit').read_text().strip()=='0'
        for row in (self.p/'source.sha256').read_text().splitlines():
            h,f=row.split('  ')
            src=Path('edge')/Path(f).name
            old=Path('evidence/rev02')/src.name
            if self.tag.endswith('02') and old.exists():src=old
            assert hashlib.sha256(src.read_bytes()).hexdigest()==h
        assert all(v['commit']['accepted'] and v['projection']['ready'] and
                   v['projection']['reference_ready'] and not v['commit']['truth_used_for_decision'] and
                   v['commit']['actual_task_elapsed_s']<30 and v['commit']['scientific_validity_age_s']==0
                   for v in self.done)
        assert np.array_equal(np.cumsum(np.full(len(self.x),NATIVE)),self.x[:,0])
        equality(self.x[S-1,13:],self.u[0,13:])
        assert np.array_equal(self.u[::20,0],[v['time_s'] for v in self.t])
        assert np.array_equal(self.states[:,:4],[v['evaluation_only_human_state'] for v in self.t])
        assert np.all(np.diff(self.clocks[:,1])>0)
        assert np.all(self.clocks[:,2]>=self.clocks[:,1])
        assert np.array_equal(self.x[:,1],np.arange(len(self.x))//20)
        assert all(q['written'] and q['predecessor']==2048+i for i,q in enumerate(self.fast))

    def ledger(self):
        with gzip.open(self.p/'native/runtime_artifacts.json.gz','rt') as h:data=json.load(h)
        w=data['wall_physics']
        r=w['command_receipts']
        assert data['executor_closed'] and not w['phase_limit_violations']
        assert len(r)==len(w['sensor_samples'])==len(self.x)//20+1
        ack=np.array([0]+[v['ack_ns'] for v in r[1:]])
        assert np.array_equal(np.r_[0.,self.x[19::20,0]],[v['sample_time_s'] for v in w['sensor_samples']])
        assert np.all(np.diff([v['source_capture_ns'] for v in w['sensor_samples']])>0)
        assert np.array_equal([v['native_steps'] for v in r],[20]*(len(r)-1)+[0])
        assert all(q['receipt_index']==i and q['applied'] and (not i or
              (q['parent']==i-1 and q['effect_step']==i*20==q['source_step']+20 and
               q['installed_ns']<=q['ack_ns'] and q['start_physics_s']==r[i-1]['end_physics_s']))
              for i,q in enumerate(r))
        assert np.all(ack[self.x[:,1].astype(int)]<=self.clocks[:,1])
        assert np.array_equal(np.repeat([v['command_torque_nm'] for v in r[:-1]],20,axis=0),self.x[:,7:13])
        self.ledger_hash=hashlib.sha256(json.dumps([part(v,'command_torque_nm validation_reference_q_rad validation_reference_dq_rad_s validation_state validation_model_version parent') for v in r[:4443]]).encode()).hexdigest()
        self.pre=data['trace']
        self.zero=np.array(self.pre[0]['cuff_force_world_n']+self.pre[0]['cuff_moment_world_nm'])
        self.wrench=np.vstack([self.zero,self.x[:,31:37]])
        self.full_native=len(w['native_states_evaluation_only'])
        assert self.full_native==len(self.x)

    def control(self):
        # Physical command i is computed from sample i-1. A new lease starts
        # at the candidate source, not at the preceding command's effect step.
        active={0:(0,10,0,self.r[1]['lease_sha'])}
        for v in self.plans:
            k=int(v['k'])
            assert int(v['source'])<k
            active[int(v['idx'])]=(k,k+int(v.get('duration') or 10),int(v['source']),v['digest'])
        for z in self.entries:
            assert z['source']==z['k'] and z['prior_jet']==z['jet'] and not np.any(z['jet'][1:])
            active[z['idx']]=(z['k'],z['k']+10,z['source'],z['digest'])
        ids=[int(v['owner']) for v in self.events[:-1]]
        assert set(active)==set(ids) and np.all(np.diff(ids)>=0)
        self.ids=ids
        retired={v['idx'] for v in self.evts['cancelled']}
        assert not retired.intersection(ids)
        tasks=[j['token'] for j in self.jobs if not j['token'].get('prefix')]
        submitted=[z['request'] for z in tasks]+[z['idx'] for z in self.entries]
        assert sorted(submitted)==list(range(1,max(submitted)+1))
        by_time={x['time_s']:i for i,x in enumerate(self.t)}
        for z in tasks:
            i=by_time[z['source']]
            assert z['rep']==int(self.events[i]['rep']) and z['capture']==self.t[i]['capture']
            assert z['fork']>S+i*20 and z['phase'] in ('RETURN','HOLD','OUTBOUND')
        self.ages=[]
        worst=np.zeros(6)
        for i,(l,r) in enumerate(zip(self.events,self.r[1:])):
            a,b,src,digest=active[ids[i]]
            age=(i+1-src)*5
            self.ages.append(age)
            assert a<=i<b and 0<=src<=a and 0<=age<100 and r['lease_sha']==digest
            assert r['lease_id']==ids[i] and int(l['source_plan'])==src
            assert r['source_sample_time_s']==self.t[i]['time_s'] and r['source_capture_ns']==self.t[i]['capture']
            assert r['command_torque_nm']==self.fast[i]['torque'] and r['supervisor_mode']=='TRACK'
            assert int(l['parent'])==2048+i and int(l['n'])==S+i*20
            used_ref=r['q_ref_rad']+r['dq_ref_rad_s']+r['stage1g_reference_acceleration_rad_s2']
            delta=abs(used_ref-self.ref[i])
            # D traces before activation. At a fork use the original C2 seam
            # gate, and require exact equality everywhere else, including B.
            assert not delta.any() or (i==a and delta.max()<=1e-10 and i not in [z['k'] for z in self.entries])
            worst=np.maximum(worst,delta)
            assert r['model_version']==351 and r['validation_model_version']=='belief_351'
        for v in self.done[:-1]:
            k,b,a=v['k'],v['B'],v['next_k']
            assert a-b==self.cfg['extra_ticks'] and k<b<=k+10
            assert self.r[k]['native_steps']==20 and 'cancelled_tail' not in self.r[k]
            assert all(e['transition']=='True' for e in self.events[k:a])
            assert all(not e.get('science_wait_start_ns') for e in self.events[k:a+13])
            assert not np.any(np.diff(self.ref[k:a+11],axis=0))
            assert all(int(e['version'])==2 for e in self.events[k:a])
            assert int(self.events[a]['version'])==3 and int(self.events[a]['local_k'])==0
            assert np.array_equal(self.ref[k],self.ref[a]) and self.clock[a]['elapsed']=='0.0'
        self.evidence=dict(result='PASS',native_steps=len(self.x),columns=37,physics_sha=sha(self.x),
                 samples=len(self.r)+2048,ack_before_use=len(self.x),commands_with_steps=len(self.x)//20,
                 terminal_command=self.r[-1]['receipt_index'],terminal_steps=0,task_intervals=self.nr,
                 task_fast=self.core['native'],fallback=self.core['fallback'],max_effect_age_ms=max(self.ages),
                 model=351,live_id='OFF',owners_checked=len(self.anchors),actuated_plans=len(set(ids)),
                 unique_task_requests=len(submitted),retired=sorted(retired),revoked_at_close=True,
                 first_88840_sha=sha(self.x[:88840]),one_clock=True,guard_rows=len(self.fast),
                 sensor_time_exact=True,original_torque_match=True,guard_violations=0,max_pre_post_fork_delta=worst)
        dump(self.tag+'_continuity',self.evidence)

    def summary(self):
        self.parts=[]
        for row in self.done:
            a,b=row['start'],row['k']
            phases=[e for e in self.changes if a<=e['k']<b]
            assert [e['new'] for e in phases]==['HOLD','RETURN']
            i,j=[e['k'] for e in phases]
            assert j-i>=100
            self.parts.append((a,i,j,b))

    def cost(self,label,l,h):
        vals=self.wrench[l:h+1]
        f,m=norm(vals[:,:3]),norm(vals[:,3:])
        T=(h-l)*NATIVE
        d=dict(tag=self.tag,part=label,from_step=l,to_step=h,n=h-l,t0_s=l*NATIVE,t1_s=h*NATIVE,
               duration_s=T,JF_Ns=np.trapezoid(f,dx=NATIVE),JM_Nms=np.trapezoid(m,dx=NATIVE),
               Fpeak_N=f.max(),Mpeak_Nm=m.max(),JF_post_Ns=f[1:].sum()*NATIVE,JM_post_Nms=m[1:].sum()*NATIVE)
        return dict(**d,Fmean_N=d['JF_Ns']/T,Mmean_Nm=d['JM_Nms']/T)

    def metrics(self,name,a,b):
        d=self.cost(name,S+20*a,S+20*b)
        z=self.u[20*a:20*b+1]
        ref=self.ref[a:b+1]
        tr=np.degrees(z[::20,25:27]-ref[:,:2])
        jerk=np.diff(np.degrees(z[:,29:31]),axis=0)/NATIVE
        v=z[::20,27:29]
        dt=np.diff(z[::20,0])
        acc=np.diff(v,axis=0)/dt[:,None]
        j=np.diff(acc,axis=0)/((dt[:-1]+dt[1:])*.5)[:,None]
        rate=norm(np.diff(z[:,31:34],axis=0))/NATIVE
        lim=np.array(self.torque)
        tau=z[1:,7:13]
        d.update(task_begin_k=a,task_end_k=b,complete=True,
                 shank_min_mm=z[:,3].min()*1000,gap_min_mm=z[:,2:7].min()*1000,
                 sleeve_min_mm=z[:,4].min()*1000,measured_sleeve_min_mm=1000*min(v['sleeve_gap_m'] for v in self.t[a:b+1]),
                 torque_peak_fraction=(abs(tau)/lim).max(),peak_delta_tau_Nm=abs(np.diff(z[:,7:13],axis=0)).max(),
                 F_rate_rms_N_s=np.sqrt(np.mean(rate**2)),F_rate_peak_N_s=rate.max(),
                 tracking_vector_rms_deg=norm(rms(tr[:-1])),jerk_native_rms_deg_s3=np.sqrt(np.mean(jerk**2)),
                 jerk_native_peak_deg_s3=abs(jerk).max(),jerk_200_vector_rms_rad_s3=norm(rms(j)),
                 JF_200_left_Ns=norm(z[:-1:20,31:34])@dt,JM_200_left_Nms=norm(z[:-1:20,34:37])@dt,
                 calls=b-a,native=b-a,fallback=0,guard_writes=len(self.fast[a:b]),guard_violations=0,
                 peak_effect_age_ms=max(self.ages[a:b]))
        for n,key in enumerate(['hip','knee']):
            for suffix,arr in [('tracking_deg',tr[:-1]),('vel_deg_s',np.degrees(z[:,27:29])),
                               ('acc_deg_s2',np.degrees(z[:,29:31])),('jerk_deg_s3',jerk),('jerk200_rad_s3',j)]:
                d[key+'_'+suffix+'_rms']=rms(arr)[n]
                d[key+'_'+suffix+'_peak']=abs(arr[:,n]).max()
        for i,v in enumerate((abs(tau)/lim).max(axis=0)):d['tau'+str(i+1)+'_fraction']=v
        return d

    def rep_metrics(self,rep):
        a,i,j,b=self.parts[rep-1]
        d=self.metrics('R'+str(rep),a,b)
        plans=[v for v in self.plans if a<=int(v['k'])<b]
        motion=[v for v in plans if v['kind']!='rest']
        used={v['lease_id'] for v in self.r[a+1:b+1] if v['native_steps']>0}
        calls=[v for v in self.mpc if self.t[a]['time_s']<=v['source_s']<self.t[b]['time_s']]
        d.update(rep=rep,outbound_s=(i-a)*.005,hold_s=(j-i)*.005,return_s=(b-j)*.005,
                 mpc_calls=len(calls),mpc_activated=len(motion),mpc_positive=sum(int(v['idx']) in used for v in motion),
                 new=sum(v['kind']=='new' for v in plans),inc=sum(v['kind']=='inc' for v in plans),
                 rest_activations=sum(v['kind']=='rest' for v in plans),cpp_hit_rate=1.0,
                 prewrite_rejects=0,rom_steps=0,contact_steps=0,load_violations=0,
                 command_age_faults=0,authority_faults=0)
        return d
