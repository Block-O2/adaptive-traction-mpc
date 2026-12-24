"""Read and validate each new physical session before comparisons. Failed trials stay separate."""
from common3 import *
from performance import collect
from verify import verify
from contextlib import redirect_stdout
import pandas as pd
def checked(d):
    tag=d.tag
    for f in d.blocks:assert digest(d.p/'segments'/f['file'])==f['sha256']
    with open('logs/'+tag+'_audit.txt','w',encoding='utf8') as fd,redirect_stdout(fd):
        verify(d);collect(d)
    for ln in (d.p/'source.sha256').read_text().splitlines():
        expected,path=ln.split('  ',1)
        assert digest(d.p/'code'/Path(path).name)==expected
    assert (d.p/'abi.sha256').read_bytes()==Path('../iHEAR-REP-2/runs/R30/abi.sha256').read_bytes()
def profile(z,y,T):
    q,v,a=np.split(z[:,25:31],3,axis=1);W=z[:,31:37]
    e=np.rad2deg(q[:-1:20]-y[:-1,:2])
    J=np.diff(a,axis=0)/DT
    mtor=m.measured_tau(q,W)
    eff=(v*mtor).sum(axis=1)
    j200=np.diff(y[:,4:],axis=0)*200
    peak=norm(W[:,:3]).argmax()
    return dict(**wr_metrics(W,T),**integrals(q,mtor,W,T),**kine(q,v,a,J),**m.surface(q,W),
      **{'ref_'+k:u for k,u in kine(*np.split(y,3,axis=1),j200).items()},
      F90=np.percentile(norm(W[:,:3]),90),F99=np.percentile(norm(W[:,:3]),99),
      peak_h_deg=np.rad2deg(q[peak,0]),peak_k_deg=np.rad2deg(q[peak,1]),
      dF_RMS=m.rms(norm(np.diff(W[:,:3],axis=0)))/DT,dF_max=norm(np.diff(W[:,:3],axis=0)).max()/DT,
      tracking=m.rms(norm(e)),track_h=m.rms(e[:,0]),track_k=m.rms(e[:,1]),track_h_pk=abs(e[:,0]).max(),track_k_pk=abs(e[:,1]).max(),
      torque_use=(abs(z[1:,7:13])/[436,436,194,102,66,66]).max(),gap_min=z[:,2:7].min()*1000,gap_mobile=z[:,3:7].min()*1000,
      Jwork=intg(eff,T),Pmax=abs(eff).max())
def summarize(tag):
    d=Data(tag)
    checked(d)
    base=Data('D0') if tag!='D0' else d
    R=d.cfg['repetitions']
    hs=read('checks/'+tag+'_continuity.json')
    resources=read('checks/'+tag+'_resources.json')
    rows0=rows('tables/'+tag+'_repetitions.csv')
    plan=read(d.raw/'planning.json')
    # Require continuous prefix equivalence in *this* session, plus stage ownership.
    stop=d.parts[min(R,4)-1][-1] if tag=='D0Z' else d.parts[1][-1]
    for i in range(min(R,4) if tag=='D0Z' else 2):
        z,q,_=source(d,i+1)
        if tag=='D0':
            baseold=load_rep2()
        else:baseold=base
        w,u,_=source(baseold,i+1);equal(z,w,'matched physical');equal(q,u,'matched reference')
    if tag=='D0':
        for i in range(3,R+1):
            z,q,_=source(d,i);w,u,_=source(baseold,i)
            equal(z,w,'matched physical');equal(q,u,'matched reference')
    src=read(d.raw/'sources.json') if tag!='D0' else []
    act={int(k['idx']):int(k['k']) for k in d.plans}
    evid=[];pref=[];stats=[];history=[];phases=[]
    for s in src:
        a,h,t,b=d.parts[s['rep']-1]
        assert s['D_from']==2 and s['R_from']==s['rep']-1
        j=s['rep'];o=np.load(d.raw/f'source{j}.npz')
        orig=source(d,2);prior=source(d,j-1)
        D0=orig[1][:orig[2][1]+1];R0=prior[1][prior[2][2]:]
        Dm=o['D'];Rm=o['R'];target=o['target']
        assert sha(Dm)==s['D_sha'] and sha(Rm)==s['R_sha'] and sha(target)==s['sha']
        err=max(abs(Dm-D0).max(),abs(Rm-R0).max())
        assert err<1e-9 and d.parts[j-2][-1]<a
        goal=sh.shape(Dm,Rm,**s['cfg']['shape'])
        assert abs(goal-target).max()<1e-9
        z,q,*_=d.interval(a,h)
        p,ref,*_=base.interval(*base.parts[j-1][:2]) if j<=len(base.parts) else base.interval(*base.parts[-1][:2])
        def align(x):
            return np.array([np.interp(np.linspace(0,1,len(goal)),np.linspace(0,1,len(x)),y) for y in x.T]).T
        dq=np.degrees(align(q[:,:2])-ref[:,:2]);dp=np.degrees(align(z[::20,25:27])-p[::20,25:27])
        goal_diff=np.degrees(target[:,:2]-ref[:,:2])
        vals=dict(tag=tag,rep=j,source_err=err,build_ms=s['build_ms'],mode=s['cfg']['mode'],
            begin_k=a,prior_T_k=d.parts[j-2][-1],duration_diff=(len(q)-len(goal))*.005,
            target_norm=m.rms(norm(goal_diff)),actual_ref_change=m.rms(norm(dq)),actual_q_change=m.rms(norm(dp)),
            target_residual=m.rms(norm(dq-goal_diff)),start_residual=m.rms(norm((dq-goal_diff)[:200])),
            center_residual=m.rms(norm((dq-goal_diff)[200:900])),end_residual=m.rms(norm((dq-goal_diff)[900:])),
            wall_time_residual=m.rms(norm(np.degrees(q[:min(len(q),len(goal)),:2]-target[:min(len(q),len(goal)),:2]))))
        for col,l in enumerate(['hip','knee']):
            f=goal_diff[:,col]
            vals[l+'_target_max']=abs(f).max();vals[l+'_residual_rms']=m.rms(dq[:,col]-f)
            vals[l+'_physical_rms']=m.rms(dp[:,col]);vals[l+'_physical_max']=abs(dp[:,col]).max()
            if f@f>1.e-8:vals[l+'_ref_gain']=f@dq[:,col]/(f@f);vals[l+'_physical_gain']=f@dp[:,col]/(f@f)
        pp=[x for x in plan if x.get('rep3',{}).get('rep')==j]
        assert len(pp)>0 and pp[0]['request_id']==s['first']
        choices=[];prev=False;switches=0
        for r in pp:
            u=r['rep3'];num=r['request_id'];active=num in act
            assert (r['choice']['lane']=='rep3')==u['chosen']
            line=dict(tag=tag,request=num,activated=active,selected=r['selected'],lane=r['choice']['lane'],
                    solve_ms=r['solve_ms'],**u)
            if active:assert act[num]==a+u['k']
            chosen=active and u['chosen']
            if prev and not chosen:switches+=1
            prev=chosen
            if u['state']!='off':choices.append(line)
            pref.append(line)
        vals.update(attempts=len(choices),passed=sum(x['state']=='passed' for x in choices),
            selected=sum(x['chosen'] for x in choices),activated=sum(x['chosen'] and x['activated'] for x in choices),
            projected=sum(any(x['projected_axes']) for x in choices),return_to_D=switches,
            mean_extra_ms=np.mean([v['extra_ms'] for v in choices]) if choices else 0.,
            peak_extra_ms=max([v['extra_ms'] for v in choices],default=0.))
        evid.append(vals)
    for j,(a,h,t,b) in enumerate(d.parts,1):
        z,q,tr,e,_=d.interval(a,b)
        if a==0:z[0]=np.load(d.p/'front.npz')['data'][-1]
        assert int(rows0[j-1]['rep'])==j
        for name,l,r in [('OUT',a,h),('HOLD',h,t),('RET',t,b),('ALL',a,b)]:
            xx=z[20*(l-a):20*(r-a)+1];u=q[l-a:r-a+1]
            data=profile(xx,u,(r-l)*.005)
            if name=='ALL':
                assert abs(float(rows0[j-1]['JF_Ns'])-data['JF'])<1e-8
            plans=[v for v in plan if l<=round((v['source_s']-10.24)*200)<r]
            event=e[l-a:r-a]
            control=np.array([(v['candidate_ns']-v['begin_ns'])*1e-6 for v in event])
            solver=np.array([v['solve_ms'] for v in plans])
            row=dict(tag=tag,rep=j,phase=name,**data,complete=True,track_steps=r-l,cpp_fallback=hs['fast_path']['fallback'],
                age_ms=max((v['k']+1-v['source_plan'])*5 for v in event),
                new=sum(v['selected']=='new' for v in plans),inc=sum(v['selected']=='inc' for v in plans),
                approved=sum(v['request_id'] in act for v in plans),
                control_mean=control.mean(),control_p95=np.percentile(control,95),control_max=control.max(),
                control_over_5ms=int((control>5).sum()),wait_frames=sum(bool(v.get('science_wait_start_ns')) for v in event))
            if len(solver):row.update(planner_mean=solver.mean(),planner_p95=np.percentile(solver,95),planner_max=solver.max())
            phases.append(row)
    save(tag+'_detail',phases);save(tag+'_interface',evid);save(tag+'_attempts',pref)
    write('checks/'+tag+'_validated.json',dict(tag=tag,repetitions=R,events=len(src),source=src,
      prefix_equal_through=stop,physical=hs['physics37_sha256'],**{k:resources[k] for k in ('wall_s','peak_rss_kib','disk_bytes')}))
    print(tag,'PASS',[(round(r['JF'],4),round(r['JM'],4)) for r in phases if r['phase']=='OUT'],flush=True)
if __name__=='__main__':
    for tag in sys.argv[1:]:summarize(tag)
