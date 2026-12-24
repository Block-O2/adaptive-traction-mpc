"""Research planner interface. No plant access. Only completed reference samples cross IPC."""
import os,time,hashlib,json
import numpy as np
from shapes import shape,limits
from pathlib import Path
from unittest.mock import patch
opt=json.loads(os.environ.get("REP3_OPT","{}"))
history={}
def enabled(rep):
    return 3<=rep<=opt.get('last',3) and 'mode' in opt
def remember(rep,phase,ref,terminal):
    if opt and rep>=2 and rep<=opt.get('last',3)-1 and terminal<0:
        if (rep==2 and phase=='OUTBOUND') or phase=='RETURN':
            history.setdefault((rep,phase),[]).append(ref.reshape(6).copy())
def attach(j,f,phase):
    if enabled(f.rep) and phase=='OUTBOUND' and j.base.row.get('outbound_entry'):
        a=history[2,'OUTBOUND']
        b=history[f.rep-1,'RETURN']
        # Last reference stationary before each transition and at the endpoint.
        assert np.max(np.abs([a[-1][2:],b[-1][2:]]))<1e-10
        j.z['past']=(np.array(a+[a[-1]]),np.array(b+[b[-1]]))
def digest(x):
    return hashlib.sha256(x.tobytes()).hexdigest()
def prepare(b,z):
    t=z['token'];rep=t['rep']
    start=time.monotonic_ns()
    D,R=z['past']
    cfg=opt['shape']
    y=shape(D,R,**cfg)
    data=dict(rep=rep,D_from=2,R_from=rep-1,D_sha=digest(D),R_sha=digest(R),
        Dlen=len(D),Rlen=len(R),limits=limits(y),cfg=opt,sha=digest(y),first=t['request'])
    b.r3=(rep,t['fork'],y)
    data['build_ms']=(time.monotonic_ns()-start)*1e-6
    # Keep source copies in memory, submit to ordinary planner archive on shutdown.
    if not hasattr(b,'history3'):
        b.history3=[]
        old=b.archive
        def archive(folder):
            for d,a,c,u in b.history3:
                np.savez(folder/('source%d.npz'%d['rep']),D=a,R=c,target=u)
            (folder/'sources.json').write_text(json.dumps([q[0] for q in b.history3],indent=1))
            old(folder)
        b.archive=archive
    b.history3.append((data,D,R,y))
def dispatch(call,b,z):
    t=z['token']
    if 'rest' in z or t['phase']!='OUTBOUND' or not enabled(t['rep']):return call(b,z)
    if 'past' in z:prepare(b,z)
    rep,k0,y=b.r3
    assert rep==t['rep'] and (t['fork']-k0)%20==0
    k=10+(t['fork']-k0)//20
    original=b.lib.plan
    def plan(x,*args,**kwargs):
        e=original(x,*args,**kwargs)
        ts=time.monotonic_ns()
        old=e.chosen
        info=dict(rep=rep,k=k,mode=opt['mode'],state='off',chosen=False)
        b.rows[-1]['rep3']=info
        if opt['mode']=='zero' or k+10>=len(y) or k*.005>=opt.get('until',5.05) or old is None or e.box is None:
            return e
        q,v,a=np.split(y[k],3)
        q0=x.ph.start+x.st.p
        # For the original 100 ms quartic prefix v(50 ms)=(v0+u)/2+H*a0/8.
        # Invert the prefix, with a bounded servo for position error.
        desired=2*y[k+10,2:4]-v-.025*a
        vcmd=desired+np.clip(4.*(q-q0),-np.deg2rad(6),np.deg2rad(6))
        u=np.clip(vcmd,*e.box.T)
        m=len(e.groups);attempt=len(e.fail)
        addition=e.new(np.array([u]),'rep3',2)
        assert e.counts['attempts']<=91
        reason=[str(row['status']) for row in e.fail[attempt:]]+[str(val) for g in e.groups[m:] for val in g.reason]
        def loss(c):
            # Compare the actually executing half-prefix and the target in deg/s.
            xt=c.s.sample(.05)
            return float(np.sum(np.degrees(2*(xt.dq_rad_s-.5*(x.st.v+vcmd)-.0125*x.st.a))**2))
        select=False
        if addition is not None:
            select=opt['mode']=='E1' or addition.J+.45*loss(addition)<old.J+.45*loss(old)-1e-12
            if select:e.chosen=addition
        info.update(state='rejected' if addition is None else 'passed',chosen=bool(select),why=reason,
            original=old.group.lane,D_J=old.J,D_error=loss(old),extra_J=addition.J if addition else None,
            extra_error=loss(addition) if addition else None,target_q=q,q0=q0,request_u=vcmd,projected=u,
            projected_axes=abs(u-vcmd)>1e-10,extra_ms=(time.monotonic_ns()-ts)*1e-6)
        return e
    with patch.object(b.lib,'plan',plan):
        return call(b,z)
