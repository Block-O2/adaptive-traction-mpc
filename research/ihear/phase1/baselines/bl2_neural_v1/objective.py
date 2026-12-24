"""Episode reduction after a frozen rollout. Physical integrals use actual positive receipt durations."""
from study import *
from fusion_checks import assert_chain
COMP=['JF','JM','time','mean','phase_means','track','jerk','rate','smooth','Q5_excess','failure']
def cost(dt,F,M,phase,err,jerk,rate,delta,b,verified,ph):
    norm=lambda x:np.linalg.norm(x,axis=-1)
    ref=b['TASK']
    f=norm(F)
    m=norm(M)
    w=dt/ref['time']
    n=len(dt)
    rows=np.zeros((n,len(COMP)))
    rows[:,0]=f*dt/ref['jf']
    rows[:,1]=.12*m*dt/ref['jm']
    rows[:,2]=.06*w
    if verified:
        rows[:,3]=.65*(f/ref['fmean']-1)*dt/dt.sum()
        for name,weight in zip(PH,[.15,.05,.3]):
            mask=phase==name
            rows[mask,4]=weight*(f[mask]/b[name]['fmean']-1)*dt[mask]/dt[mask].sum()
    rows[:,5]=.04*w*np.mean((err/ref['track'])**2,axis=1)
    rows[:,6]=.015*w*np.mean((jerk/ref['j'])**2,axis=1)
    rows[:,7]=.01*w*(rate/ref['fr'])**2
    rows[:,8]=.005*w*np.mean((np.diff(delta,axis=0,prepend=np.zeros((1,2)))/.005/np.radians(2))**2,axis=1)
    # Exact per-person peak/RMS/mean violation. No local replacement for a global gate.
    if verified:
        quality=ph['TASK']
        for key,weight in zip(('jm','mpeak','fpeak','j','jp','track','trackpeak','fr','frpeak','fmean'),
                              (.20,.10,.08,.06,.04,.16,.08,.06,.04,1.)):
            threshold=1. if key=='fmean' else 1.05
            x=np.atleast_1d(quality[key])/np.atleast_1d(ref[key])
            rows[-1,9]+=weight*np.maximum(0.,x-threshold).mean()
    # Preserve component ratios only for extreme totals. Failure is worse than every completed task.
    divisor=max(1.,rows.sum()/6.)
    rows[:,:10]/=divisor
    if not verified:rows[-1,10]=8.
    return rows,divisor

def reduce_rollout(j,dest,out,raw,s):
    import metrics15 as gates
    if not (dest/'action.npz').exists():
        if s['verified']:raise AssertionError('no task decisions')
        return dict(no_action=True)
    with np.load(dest/'action.npz') as z:dec=dict(z)
    with np.load(dest/'fast.npz') as z:fast=dict(z)
    good=s['verified']
    t=fast['time']
    n=len(t)
    if good:
        with np.load(out/'native/trace.npz') as z:
            ix=np.flatnonzero(z['stage']=='TASK')
            full=z['time_s'][ix]
            assert np.allclose(t,full[:-1],atol=1e-9,rtol=0)
            dt=np.diff(full)
            f=z['physical_cuff_force_world_n'][ix]
            m=z['physical_cuff_moment_world_nm'][ix]
            x=z['evaluation_only_human_state_rad_rad_s'][ix]
            ref=z['reference_q_rad'][ix[:-1]]
            assert_chain(fast,z['cr12_actuator_command_nm'][ix[:-1]])
            assert np.array_equal(fast['ref'][:,:2],ref)
        err=np.degrees(x[:-1,:2]-ref)
        acc=np.diff(x[:,2:],axis=0)/dt[:,None]
        jerk=np.vstack([np.zeros(2),np.diff(acc,axis=0)/(.5*(dt[1:]+dt[:-1]))[:,None]])
        rate=np.linalg.norm(np.diff(f,axis=0)/dt[:,None],axis=1)
        f,m=f[:-1],m[:-1]
        assert abs(np.linalg.norm(f,axis=1)@dt-s['phases']['TASK']['jf'])<1e-7
        assert abs(np.linalg.norm(m,axis=1)@dt-s['phases']['TASK']['jm'])<1e-7
    else:
        # Only written prefix intervals, including the last partial interval. No future completion is inferred.
        ticks={round(y['start_physics_s']*4000):y for y in raw['wall_physics']['command_receipts'] if y['applied']}
        dt=np.array([.00025*ticks.get(round(v*4000),{}).get('native_steps',0) for v in t])
        f,m=fast['wrench'][:,:3],fast['wrench'][:,3:]
        err=np.degrees(fast['estimate'][:,:2]-fast['ref'][:,:2])
        jerk=np.zeros((n,2));rate=np.zeros(n)
        if n>1:rate[1:]=np.linalg.norm(np.diff(f,axis=0),axis=1)/.005
        if n>2:jerk[2:]=np.diff(fast['estimate'][:,2:],axis=0,n=2)/.005**2
    if j['split']=='train':b=summary(base(j['h'],j['noise']))['phases']
    elif j['split']=='dev':b=summary('dev_B_'+j['h'])['phases']
    else:b=summary('test_B_'+case_key(j['h'],j['noise']))['phases']
    comp,div=cost(dt,f,m,fast['phase'],err,jerk,rate,fast['executed'],b,good,s.get('phases'))
    bins=dec['first']
    assert np.array_equal(bins,np.arange(0,n,2))
    interval=np.add.reduceat(dt,bins)
    costs=np.add.reduceat(comp,bins,axis=0)
    reward=-costs.sum(1)
    code='success' if good else ('deadline' if any(k in str(s.get('reason')).upper() for k in ('TIMEOUT','DEADLINE','EXPIRED')) else 'protection_or_failure')
    terminal=np.full(len(bins),'running',dtype='<U24')
    terminal[-1]=code
    obs=dec['observation']
    # Explicit absorbing terminal, not a fabricated post-failure sensor reading.
    np.savez_compressed(dest/'rollout.npz',next_observation=np.vstack((obs[1:],np.zeros_like(obs[:1]))),
        dt=interval,reward=reward,constraint_costs=costs,columns=COMP,termination_status=terminal,
        policy_version=j['hash'],force_norm=np.linalg.norm(f,axis=1),moment_norm=np.linalg.norm(m,axis=1),dt_fast=dt)
    stats=dict(costs=dict(zip(COMP,costs.sum(0))),divisor=div,reward=reward.sum(),samples=len(obs),
        code=code,actual_time=dt.sum(),prefix_jf=np.linalg.norm(f,axis=1)@dt,prefix_jm=np.linalg.norm(m,axis=1)@dt,
        action_rms=np.sqrt(np.mean(dec['sampled_action']**2,axis=0)),
        delta_rms_deg=np.degrees(np.sqrt(np.mean(fast['executed']**2,axis=0))),
        accepted=np.mean(fast['gate']=='accepted'),changed=np.mean(np.any(fast['actual']!=fast['b6'],axis=1)),
        gates={str(k):int(np.sum(fast['gate']==k)) for k in np.unique(fast['gate'])},
        filter_modified=np.mean(fast['filter_status']!='SAFE_UNCHANGED'))
    if good:
        stats['quality']=gates.compare(s['phases'],b)
        stats['return_gain']=100*(1-s['phases']['RETURN']['fmean']/b['RETURN']['fmean'])
    return stats
