"""Same-source, two-generation simulation exchange. No actuation API."""
import rt_bus
from common import (lab,rt,upper,planner,revised,worker,require,now,cpu,Box,replace,os,np,
                    guard6,store,pickle,copy,handoff,Path)
from cd_assets import make,current,install,prepare,belief,snapshot,pr
from admission import Delayed
from task_cpp_adapter import Native,task_core,fast_native,Rotation,speed

def preview(t,f,p,a,maps,k):
    # No publication, history write, permit, command slot or robot access.
    h=t.ref_hist;d=t.d;z=d['monitor'].latest
    x=Box(f=f,first=t.first,phase=p.phase,plan=p,parent=t.w.active_receipt_index,step=t.w.steps,version=d['task_phase_version'],
        prev=lab.command(d['last_command'],d['last_command_robot_position_m']),
        prev_s=d['last_command_source_sample_s'],prev_t=d['last_command_receipt_physics_s'],
        samples=tuple(h.samples[-8:]),since=h.valid_since,response=tuple(d['command_response_history'].rows[-4:]),
        valid=z.fast_motion_valid,stamp=z.sample_timestamp_s,dt=z.fast_alignment_interval_s,model=a.key[0])
    jet=lab.jet(p.x(k))
    key,buf=maps[2][0]
    require(key==jet.tobytes(),'PREVIEW_REFERENCE')
    pair=getattr(a,'first_pair',None)
    oldbytes=t.map_bundle[2][0][1]
    if pair and pair[0] is buf and pair[1] is oldbytes:
        (mapping,cert),oldmap=pair[2:]
    else:
        mapping,cert=pickle.loads(buf)
        oldmap=pickle.loads(oldbytes)[0]
    # Transfer only the instantaneous feedback mismatch. Do not modify the
    # new waypoint, physical geometry certificates, gains or reference history.
    r0=oldmap.execution_target.robot_cuff_target.world_from_cuff
    r1=mapping.execution_target.robot_cuff_target.world_from_cuff
    g=speed.ex.DEFAULT_LOW_LEVEL_COMMAND_GAINS
    rot=lambda x:Rotation.from_matrix(x.rotation@f.meas.attachment_rotation_matrix.T).as_rotvec()
    def inverse(meas):
        q,v=np.split(meas.obs.as_array(),2)
        pd=t.config.position_gain*(jet[0]-q)+t.config.velocity_gain*(jet[1]-v)
        return fast_native.regressor2(q,v,pd)@lab.belief.beta
    offset=np.r_[g.position_n_per_m*(r0.translation-r1.translation),
        g.orientation_nm_per_rad*(rot(r0)-rot(r1)),inverse(t.f)-inverse(f)]
    c=Box(first=t.first,tool=lambda *args,**kw:cert,fade_start=k,offset=offset)
    packet=Native.pack(Box(c=c),x,jet,mapping)
    header=packet[0][:14]+(a.key[0],k,offset)
    raw=task_core.compute(a.ctx,(header,*packet[1:]))
    u=raw['final'][3]
    step=float(np.linalg.norm(u-x.prev.tau))
    require(np.isfinite(step) and step<.5,'TRANSFER_STEP')
    require(raw['flags'][4] and raw['flags'][6] and raw['flags'][9],'TRANSFER_FILTER')
    return step,u.copy(),offset

def check(t,p,j,a,y,f,phase):
    k=f.k
    require(guard6.same(a.graph) and guard6.same(a.guard) and guard6.same(a.content),'CONTENTS')
    require(not t.engine.active and t.buffer is None and t.core.pending is None and t.core.rejected is None
        and not t.slot.unknown and not t.slot.revoked and not t.slot.item and not t.up.job and t.up.proc.pending is None
        and not t.up.drop and t.w.active and t.w.steps==t.step(k) and not t.d.get('stage1g_owner_revoked'),'BUSY')
    prior=t.w.applied_commands[-1]
    require(prior['applied'] and prior['ack_ns']>=prior['installed_ns']>=prior['permit_ns'] and
        prior['receipt_index']==t.w.active_receipt_index==t.first+k and prior['native_steps']==0,'ACK')
    require(y['key']==a.key and y['prior']==p.packet.key==p.lease.model==lab.key and a.key[0]==lab.key[0]+1,'KEY')
    require(y['request']==j.idx==p.lease.request and y['source']==p.packet.source==j.f.t and
        y['fork']==t.step(k)==p.lease.begin and k==j.b==p.begin and p.valid(k) and
        phase is p.phase and (k+1-p.source)*.005<.1,'LEASE')
    require(y['proof']==p.proof and y['digest']==p.s.digest==p.lease.digest==planner.channel.identity(p.s),'PROOF')
    maps=y['maps']
    require(maps[0]==p.s.digest and maps[1]==a.sig and len(maps[2])==10,'MAP')
    require(a.x['cl'].evaluate(f.obs.as_array()[:2])>=0 and
        handoff.reserve(f.obs.as_array()[2:],f.slow,lab.jet(p.x(k))),'CLEARANCE')

def fault_checks(t,p,j,a,y,f,phase):
    rows=[]
    for field,value in [('request',-1),('source',0.),('fork',-1),('digest','stale'),('proof',None),
                ('maps',(y['digest'],pr.mapper_id,())),('key',lab.key),('prior',a.key)]:
        try:check(t,p,j,a,dict(y,**{field:value}),f,phase)
        except RuntimeError as e:rows.append(dict(test=field,result=str(e),k=f.k))
        else:raise AssertionError('fault accepted '+field)
    return rows

class Exchange:
    def __init__(self,t):
        self.t=t
        t.force_expiry=t.strict and os.environ.get('CD_FAULT')=='late_write'
        self.live=os.environ.get('CD_MODE','dry')=='write'
        if self.live:
            require(t.front.cd_authorized and t.mode==os.environ['RT_SIM']==t.front.mode and t.paced==t.front.pace and t.w.scientific
                and Path(os.environ['CL_RUN']).parent.name.startswith('D'),'ISOLATED')
        self.worker=t.front.asset_slot
        self.next=self.certificate=None
        self.request=None
        self.delivery=[]
        self.trials=[];self.commits=[];self.faults=[];self.consumption=[]
        self.used=set()
        self.last=-1000
        self.raw=t.up.proc.link.submit
        t.up.proc.link.submit=self.submit
    def close(self):
        store('switches.json',dict(mode='write' if self.live else 'dry',trials=self.trials,commits=self.commits,
            faults=self.faults,consumption=self.consumption,delivery=self.delivery))
    def submit(self,z):
        a=self.next
        t=self.t
        if a and 'rest' not in z and t.f.k-self.last>=160:
            f=t.f
            require(f.t==z['token']['source'] and z['token']['key']==lab.key,'CURRENT_SOURCE')
            try:
                o,it=t.original_update(f.meas,a.x['mo'],human_model_version='belief_'+str(a.key[0]))
                require(it is f.it,'TRIAL_SOURCE')
                state=o.as_array()
                z=dict(z,trial=(a.x['belief'],a.key,np.array([state[:2],state[2:],f.slow])))
            except Exception as e:
                self.trials.append(dict(k=f.k,reason='TRIAL_OBSERVER:'+repr(e)))
                self.next=None
        reply=self.raw(z)
        if 'trial' in z:
            self.request=z['token']['request']
        return reply
    def poll(self,f):
        t=self.t;k=f.k
        packet=t.front.tap.poll()
        if t.front.tap.error:self.next=None;return
        if packet is not None and not self.worker.running and self.next is None:
            try:
                require(k-60<=packet[0]<=k,'EXPIRED')
                self.worker.submit(t,packet)
                self.offer=int(packet[0])
            except Exception as e:self.trials.append(dict(k=k,reason=repr(e)))
        if self.worker.running:
            a,error=self.worker.take()
            if a and a.parent!=lab.key:error='STALE_ASSET'
            if error:self.trials.append(dict(k=k,reason=error))
            elif a:self.next=a
        if self.next and k-self.offer>135:
            self.trials.append(dict(k=k,reason='STALE_PREPARATION'));self.next=None
    def receive(self,f,j):
        # At most one read per frame. Invalid and late data have no authority.
        if self.certificate and (j is None or j.idx!=self.certificate['token']['request'] or self.next is None):
            self.delivery.append(dict(k=f.k,reason='EXPIRED_BUFFER'))
            self.certificate=None
        if self.request is None:return
        try:
            reply=rt_bus.receive()
            if reply is None:return
            require(j is not None and self.next and not j.rest and j.b>=f.k and
                    reply['token']==j.z['token'] and reply['input_sha']==j.sha and
                    j.idx==self.request and j.base is self.t.up.p,'STALE_REPLY')
            require(self.certificate is None,'DUPLICATE')
            if j.plan and j.b>f.k and 'trial' in reply:
                old=j.ans['map_bundle'][2][0][1]
                new=reply['trial']['maps'][2][0][1]
                self.next.first_pair=(new,old,pickle.loads(new),pickle.loads(old)[0])
            self.certificate=reply
            self.request=None
            self.delivery.append(dict(k=f.k,idx=j.idx,b=j.b,ready=reply['ready'],at=now(),reason='BUFFERED'))
        except Exception as e:
            self.delivery.append(dict(k=f.k,reason=repr(e)))

    def before_dispatch(self,f,phase):
        self.poll(f)
        t=self.t;u=t.up;j=u.job
        self.receive(f,j)
        if j is None or j.b!=f.k or not self.next or j.rest:return
        result=self.certificate
        self.certificate=None
        if result is None:
            if self.request==j.idx:self.delivery.append(dict(k=f.k,idx=j.idx,reason='NOT_READY'))
            return
        if not j.plan and not u.collect(j,now()):return
        if result['output_sha']!=j.ans['output_sha'] or result['token']!=j.z['token']:
            self.trials.append(dict(k=f.k,reason='STALE_PLAN'));return
        if 'decline' in result:
            self.trials.append(dict(k=f.k,reason=result['decline']));return
        if 'trial' not in result:return
        # Consume a normally returned, fully checked response before dispatch.
        # Without an eligible standby reply there is no change in B2 order.
        # Never hold the control path for background work. If the current
        # cell is already short, leave the current model and try a fresh fork.
        if t.paced and t.due-now()<3050000:
            self.trials.append(dict(k=f.k,reason='DEFER_AT_FORK'));return
        p=t.activate(j,u.p,phase,f)
        t.eligibility(p)
        y=result['trial'];a=self.next
        n=now();c=cpu()
        log=dict(k=f.k,offer=self.offer,setup_ns=a.ns,setup_cpu=a.cpu,remote_ns=y['worker_ns'],remote_cpu=y['worker_cpu'])
        log['delivery_ns']=n-result['ready']
        self.trials.append(log)
        try:
            b=a.x['belief']
            obs,it=t.original_update(f.meas,a.x['mo'],human_model_version='belief_'+str(b.sequence))
            require(it is f.it and np.max(abs(obs.as_array()-f.obs.as_array()))<.02,'OBS_JUMP')
            nf=replace(f,obs=obs)
            check(t,p,j,a,y,nf,phase)
            q=replace(p,packet=replace(p.packet,key=a.key),lease=replace(p.lease,model=a.key),proof=y['proof'])
            require(q.lease.end==p.lease.end and q.source==p.source and q.s is p.s and q.valid(f.k),'NO_EXTENSION')
            pv=now()
            log['precheck_ns']=pv-n
            step,tau,offset=preview(t,nf,q,a,y['maps'],f.k)
            log['preview_ns']=now()-pv
            log.update(step=step,cost=y['cost'],offset=offset)
            if not self.live:
                self.faults.extend(fault_checks(t,p,j,a,y,nf,phase))
                log.update(reason='DRY_VERIFIED')
                self.next=None;self.last=f.k
                return
        except Exception as err:
            log.update(reason=repr(err))
            return
        # Last deferral point. Normal plan is already live. Re-certify from
        # another sample on retry, never extend this lease.
        reserve=t.due-now() if t.paced else None
        if t.paced and os.environ.get('CD_FAULT')=='reserve' and not getattr(self,'reserve_test',False):
            self.reserve_test=True
            log['real_ns']=reserve
            reserve=min(reserve,2100000) # test only, no delay and no change to the real deadline
        log['reserve_ns']=reserve if t.paced else 0
        if t.paced and reserve<2250000:
            log.update(reason='DEFER_BEFORE_BIND');return
        self.commit(a,p,q,f,nf,y,j,log,tau,n,c)
    def commit(self,a,p,q,f,nf,y,j,log,tau,n,c):
        t=self.t;d=t.d;h=t.config;u=t.up
        bind_start=now()
        prev=current()
        old=Box(content=t.content,cconfig=t.cconfig,pred=t.pred,ctx=t.core.ctx,map=t.map_bundle,
           updater=t.loc['updater'],obs=f.obs,seal=t.sealed,weighted=t.weighted)
        def assign(v,content,config,ctx,maps,updater,obs,plan,sealed,pred,weighted):
            cache=now()
            install(v)
            log['cache_ns']=now()-cache
            b=t.belief=lab.belief
            h.human_model=d['model']=lab.mo
            d['model_sequence']=b.sequence
            t.bounds=t.loc['clearance']=lab.cl
            t.loc.update(updater=updater,belief=b,scheduler=lab.sch)
            t.front.clear=lab.cl
            t.cconfig,t.content=config,content
            t.origin_model=v.key
            t.pointers=(lab.mo,h,d['allocator'],lab.cl)
            t.pred=pred or Delayed(t.m)
            t.weighted=weighted
            t.core.ctx=ctx
            t.resources.task_assets.ctx=ctx
            t.resources.task_assets.key=v.key
            u.p,t.sealed,t.map_bundle=plan,(sealed if sealed is not None else revised.version(plan)),maps
            f.obs=obs
            worker.apply_arm(5)
            t.eligibility(plan)
            require(t.pred.adv.__globals__['model'] is lab.mo and pr.config_id(h)==pr.mapper_id
                    and handoff.context(f,plan),'ACTIVE_BIND')
        try:
            require(a.parent==prev.key and a.updater.value is a.x['belief'],'CANDIDATE_CHANGED')
            assign(a,a.content,a.cconfig,a.ctx,y['maps'],a.updater,nf.obs,
                q,None,None,None)
            require(lab.belief is a.x['belief'] and lab.key==a.key,'NOTICE_GENERATION')
            if os.environ.get('CD_FAULT')=='rollback':raise ValueError('INJECT_AFTER_BIND')
        except Exception as e:
            assign(prev,old.content,old.cconfig,old.ctx,old.map,old.updater,old.obs,p,old.seal,old.pred,old.weighted)
            log.update(reason='ROLLBACK '+repr(e))
            self.next=None
            return
        log['bind_ns']=now()-bind_start
        t.fade_start=self.last=f.k
        t.offset=log['offset']
        self.next=None
        t.front.tap.confirm(a.notice)
        model=a.model
        log['reason']='COMMIT'
        self.commits.append(dict(**log,prev=prev.key[0],new=a.key[0],key=a.key[1],mapper=a.sig.hex(),H=model.H,beta=model.beta,
            digest=p.s.digest,request=j.idx,source=p.source,begin=p.lease.begin,end=p.lease.end,ack=t.w.active_receipt_index,
            old_end=p.lease.end,preview=tau,wall_ns=now()-n,cpu_ns=cpu()-c))
    def evidence(self,j,p):
        proof=j.ans['model_use']
        require(proof['seq']==lab.belief.sequence and proof['key']==lab.key[1] and proof['mapper']==pr.mapper_id.hex()
            and proof['worker']==j.ans['pid'] and p.packet.key==lab.key,'SOLVER_PROOF')
        if proof['seq']>1 and 'cost' in proof:
            self.consumption.append(dict(**proof,k=p.begin,idx=j.idx,source=j.f.k,digest=p.s.digest))
