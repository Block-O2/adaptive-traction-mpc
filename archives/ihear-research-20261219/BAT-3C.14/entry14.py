"""Split only pure geometry under identical static inputs. No actual grant or write."""
from bench14 import *
import types
def rebind(f,**kw):
    return types.FunctionType(f.__code__,dict(f.__globals__,**kw),f.__name__,f.__defaults__)
def build():
    # Slice the active functions themselves. Keep all original checks including prediction.
    station=upper.stationary
    ic=station.__globals__['inspect_candidate']
    code=inspect.getsource(ic)
    Path('data/inspection.txt').write_text(code)
    Path('data/station.txt').write_text(inspect.getsource(station))
    A=code.index('    verify_motion(');B=code.index('    return NormalPacket(')
    signature='def geometry(path,scheduler,limits,sign,trial=None):\n'
    n=dict(ic.__globals__)
    exec(signature+code[A:B]+'    return evaluator,bounds,evidence\n',n)
    # Fresh closure per prepared packet, inputs are private until use.
    late=code[:A]+'''    evaluator,bounds,evidence=certify(path,scheduler,belief,limits,sign)
'''+code[B:]
    src=inspect.getsource(station);a=src.index(' s=normal_schedule(');b=src.index(' vs=',a)
    xx=dict(station.__globals__)
    exec('def reference(x,phase):\n'+src[a:b]+' return s\n',xx)
    pre=xx['reference']
    txt=src[:a]+' s=obtain(x,phase)\n'+src[b:]
    Path('data/delayed.txt').write_text(late+txt)
    def prepare():
        pt=Bag(q_rad=upper.start.copy(),dq_rad_s=np.zeros(2),ddq_rad_s2=np.zeros(2))
        s=pre(pt,upper.OUT);tag=s.digest
        sch,lim,ph=upper.sch,upper.lim,upper.outph
        evaluator,bounds,evidence=n['geometry'](s,sch,lim,ph.sign)
        k=service6.model_key(upper.belief,evaluator)
        limits=pickle.dumps((lim,ph.sign),5)
        def obtain(x,phase):
            if phase is not upper.OUT or not np.array_equal(jet(pt),jet(x)):raise ValueError('ENTRY_REF')
            return s
        def certify(path,scheduler,belief,ls,sign):
            if (path is not s or s.digest!=tag or scheduler is not sch or evaluator is not sch.clearance_evaluator or
                k!=service6.model_key(belief,evaluator) or k!=lab.key or limits!=pickle.dumps((ls,sign),5)):
                raise ValueError('ENTRY_BIND')
            return evaluator,bounds.copy(),evidence.copy()
        # Short isolated cut only, not an integrity mechanism for a shared cache.
        codecheck=types.FunctionType(checkcode,dict(n,certify=certify),ic.__name__)
        codecheck.__kwdefaults__=ic.__kwdefaults__
        st=types.FunctionType(stcode,dict(xx,obtain=obtain,inspect_candidate=codecheck),station.__name__,station.__defaults__)
        return rebind(d5,entry=rebind(entry,stationary=st)),obtain,certify
    env=dict(n);exec(late,env);checkcode=env[ic.__name__].__code__
    env=dict(xx);exec(txt,env);stcode=env[station.__name__].__code__
    return prepare
def main():
    os.sched_setaffinity(0,{31})
    cx=source();r=old_only(cx);prepare=build()
    pc=lab.sensor_plant();pc.data.time=T
    data=[];test=[]
    origin=json.loads((P12/'results/mainA_sample.json').read_text())
    rt0=entry(r.f)
    for m in range(1,21):
        g=Lean(rt0);g.k=0
        s=slot.Source(40200,2011,rt0.lease,0,0,m*250000,tuple(ref0.ravel()),tuple(cx.c.tau))
        g.publish(s);p=slot.Proposal(s,40200+m,2011,tuple(cx.c.tau),0,True);g.put(p)
        v=g.review4(rt0,p,max(0,m*250000-500000),True,conditional=True)
        assert v==('TRACK' if m==20 else 'INVALID_OR_LATE')
        test.append(dict(m=m,label=v))
    dump('gate',test)
    _,get,verify=prepare()
    try:get(Bag(q_rad=anchor+.001,dq_rad_s=zero,ddq_rad_s2=zero),upper.OUT)
    except ValueError as e:assert str(e)=='ENTRY_REF'
    else:raise AssertionError('stale ref')
    try:verify(rt0.s,upper.sch,upper.belief,upper.lim,upper.outph.sign)
    except ValueError as e:assert str(e)=='ENTRY_BIND'
    else:raise AssertionError('identity')
    for i in range(-4,24):
        for mode in ('DC' if i%2==0 else 'CD'):
            obs,mon=copy.deepcopy(cx.obs),copy.deepcopy(cx.mon)
            pc.data.time=T;d=isolate(initfb(pc));d['supervisor']=copy.deepcopy(cx.a['supervisor'])
            g=task_base(pc,d);g.fb.commit(cx.c,T,T,ref0)
            t=tick()
            if mode=='C':run,_,_=prepare()
            else:run=d5
            work=tick()-t
            tc=cpu();t0=tick()
            frame=Bag(meas=r.f.meas,t=r.f.t,capture=t0)
            f,task,split=accept_target(obs,mon,frame,cx.c,cx.since)
            pc.data.time=f.t;checks(f,pc)
            t1=tick()
            p,s,ref,u,y,z,b=run(g,f,task,split,cx.nxt,T,t0,tick(),True)
            end=tick();ct=cpu()-tc
            assert p.lease==rt0.lease and p.s.digest==rt0.s.digest
            eq(p.row,dict(rt0.row,origin_capture_ns=f.capture))
            assert np.array_equal(lab.vec(u),origin['post']) and np.array_equal(y.a,origin['target_accel1']) and np.array_equal(z.a,origin['target_accel2'])
            assert g.fb.history.rows[-1]['receipt_index']==2010 and g.g.state=='FAULT' and g.bk.pending is None
            if mode=='D':orig=(p.row,u,y,z,g.g.pending.tau)
            else:alt=(p.row,u,y,z,g.g.pending.tau)
            data.append(dict(group=mode,i=i,t0=t0,tend=end,prep=work if mode=='C' else 0,estimate=t1-t0,entry=b['entry']-t1,stop=b['backup']-t0,
                feedback=b['feedback']-b['context'],predictor=b['predicted']-b['feedback'],ready=b['next_ready']-t0,wall=end-t0,cpu=ct,
                total=(end-t0)+(work if mode=='C' else 0)))
        eq(orig[1:],alt[1:])
    dump('init_ns',data)
    dump('init_us',[stat(mode,k,[r[k] for r in data if r['group']==mode and r['i']>=0]) for mode in 'DC' for k in list(data[0])[4:]])
    print('DONE',len(data))
if __name__=='__main__':main()
