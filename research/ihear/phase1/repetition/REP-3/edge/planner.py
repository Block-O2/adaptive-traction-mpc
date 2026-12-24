from final6 import Box, HOLD, OUT, RET, begin, belief, bind, bridge, channel, cl, clean, close_job, components, dataclasses, fork_values, go, inspect_candidate, jet, key, launch, lim, make_job, make_plan, mark, mo, model_key, normal_schedule, now, np, qualify, receive, rt, sample_ok, sch, select, spec, step, timers
import upper
import rep3
from dataclasses import replace
from pathlib import Path
import inspect
solve_motion=channel.solve
def sample_ok(f,k,prev=None):
    # The real timestamp must match the independently accumulated binary64
    # witness for this exact integer sample. Retain the original history gates.
    return (f.k==k and step(k)==f.native_step and f.t==f.witness==f.obs.sample_timestamp_s==f.it.sample_timestamp_s
            and f.capture>0 and (prev is None or (prev.k==k-1 and prev.capture<f.capture and prev.t<f.t))
            and np.isfinite(f.fast).all() and np.isfinite(f.slow).all())
def review(z):
    t=z['token'];u=z['input'];x=u['x'];ph=u['phase'];phase=u['task_phase']
    if (t['key']!=model_key(belief,cl) or u['source']!=t['source'] or t['fork_s']!=u['epoch_s']
        or phase.value!=t['phase']):raise ValueError('REST_TOKEN')
    if np.any(jet(x)[1:]) or not rt.in_original_terminal_box(spec,x.q_rad,spec.start_return_target_rad if phase is RET else go):
        raise ValueError('NOT_REST')
    s=z['rest']
    if s is None:
        s=normal_schedule(fork_values(x),(0,0),rt._candidate('BAT_stationary',phase,x.q_rad,np.zeros(2),spec))
    elif s.candidate.phase is not phase or channel.identity(s)!=t['owner'] or s.digest!=t['owner']:
        raise ValueError('REST_OWNER')
    m=now()
    vs=components(np.zeros((1,2)),x=x,sign=ph.sign,hard_accel=lim.acceleration,
                  span=abs(go-spec.start_return_target_rad),model=mo,residual=u['residual'],arm='C3')
    n=now()
    packet,proof=inspect_candidate(s,sch,belief,lim,ph.sign,u['source'],vs[-1][0],vs[1][0])
    return dict(packet=packet,checks=proof,digest=s.digest,marks=(m,n,now()))
def dispatch(b,z):
    if 'rest' in z:return review(z)
    return rep3.dispatch(solve_motion,b,z)
def package(j):
    # Use the residual already computed from this exact measured event. Never send an Owner.
    z=j.z
    u={k:z['input'][k] for k in ('x','phase','task_phase','source','epoch_s','residual')}
    return dict(token=z['token'],input=u,rest=j.base.s if j.reused else None)
def issue(proc,j):
    if proc.pending is not j or hasattr(j,'sha'):raise ValueError('ISSUE_ONCE')
    j.sent=mark()
    j.sha,j.size=proc.link.submit(package(j))
    j.post=mark()
def accept(proc,j,a):
    if proc.pending is not j or j.plan is not None:raise ValueError('NOT_CURRENT')
    t=j.z['token'];p=j.base
    if a['pid']!=proc.link.pid or a['input_sha']!=j.sha or a['token']!=t:raise ValueError('IPC_IDENTITY')
    if 'error' in a:raise ValueError(a['error'])
    if (t['base']!=bind(p) or t['owner']!=p.s.digest or t['request']!=j.idx or t['fork']!=step(j.b)
        or t['source']!=j.f.t or t['capture']!=j.f.capture or t['phase']!=j.phase.value
        or not np.array_equal(jet(p.x(j.b)),jet(j.x))):raise ValueError('REST_REQUEST')
    packet=a['packet'];s=packet.normal
    if (packet.key!=model_key(belief,cl) or packet.key!=key or t['key']!=key or packet.source!=j.f.t
        or s.candidate.phase is not j.phase or a['digest']!=s.digest or channel.identity(s)!=s.digest
        or (j.reused and s.digest!=p.s.digest)):raise ValueError('REST_CONTENT')
    if j.reused:packet=replace(packet,normal=p.s)
    r=dict(request_id=j.idx,selected='rest',digest=s.digest,origin_digest=p.row['origin_digest'],
           origin_capture_ns=p.row['origin_capture_ns'],source_s=j.f.t,checks=a['checks'])
    j.plan=make_plan(j.b,j.f.k,p.origin,j.phase,j.ph,packet,None,r)
    j.ans=a
    qualify(j)
    return True
def times(j):
    if not j.rest or j.ans is None:return timers(j)
    a=j.ans
    data=timers(Box(**{**vars(j),'ans':None}))
    x,y,z=a['marks']
    return dict(**data,worker=a['pid'],received=a['collected'],decoded=a['decoded'],ws=a['start'][0],we=a['finish'][0],
                solve_ms=(y-x)*1e-6,proof_ms=(z-y)*1e-6,input_sha=j.sha,output_sha=a['output_sha'])
def launch_remote(proc,p,f,b,phase,evidence,release,hold):
    if proc.pending is not None:raise ValueError('SECOND_REQUEST')
    if not sample_ok(f,f.k) or f.k<=p.source or not p.valid(f.k):raise ValueError('STALE_SAMPLE')
    if phase is not p.phase and (evidence is None or evidence>f.k):raise ValueError('NO_PHASE_EVIDENCE')
    proc.counter+=1
    a=mark()
    j=make_job(proc.counter,p,f,b,phase)
    j.z['token']['rep']=f.rep
    # Initial OUTBOUND is a stationary *launch*, even with nonzero lease id.
    if p.row.get('outbound_entry') and phase is OUT:
        if p.phase is not OUT or p.kind!='rest' or b!=p.begin+10:
            raise ValueError('LAUNCH_OWNER')
        j.rest=False
    j.process=proc;j.evidence=evidence;j.build=a;j.release=release
    j.reused=j.rest and p.kind=='rest' and p.phase is phase
    if not j.rest:
        if hold:raise ValueError('NOT_REST')
        rep3.attach(j,f,phase.value)
        begin(proc,j)
    else:
        proc.pending=j
        if not hold:issue(proc,j)
    return j
def audit_rest(j,log):
    # Only the separate validation run imports the synchronous oracle.
    if not j.rest:return
    b=Box(pending=None,counter=j.idx-1)
    orig=launch(b,j.base,j.f,j.b,j.phase,j.evidence,j.release)
    qualify(orig)
    def value(u):
        p=u.plan
        return clean([p.row,p.source,p.origin,dataclasses.asdict(p.lease),p.packet.key,p.packet.source,bridge.encode(p.s),u.nxt])
    a,b=value(orig),value(j)
    assert a==b and np.array_equal(orig.nxt,j.nxt)
    log.append(dict(idx=j.idx,source=j.f.k,target=j.b,equal=True,oracle=a,remote=b))
class Pipeline:
    def __init__(self,proc,p):
        self.proc=proc;self.job=None;self.p=p;self.closed=[]
        self.drop=None;self.events=[];self.matches=[]
    def submit(self,f,phase,evidence,a):
        assert self.remote
        old=self.job
        if old:
            if not (old.rest and old.phase is OUT and phase is HOLD and evidence==f.k):
                raise ValueError('STALE_PHASE')
            b=old.b
            if not old.plan:
                # Revoke immediately. One discarded packet can still be in flight.
                # The replacement cannot be sent until that packet is drained.
                self.drop=(old.idx,old.sha)
            self.closed.append(dict(source=old.f.k,idx=old.idx,b=b,k=f.k,why='PHASE_CHANGED',
                                    done=old.done[0] if old.plan else None))
            self.events.append(dict(kind='cancel',idx=old.idx,at=now(),inflight=not old.plan))
            close_job(self.proc,old)
        else:b=f.k+9
        self.job=launch_remote(self.proc,self.p,f,b,phase,evidence,a[0],self.drop is not None)
    def collect(self,j,until):
        proc=self.proc
        if j.z['token']['rep']!=self.rep or j.f.rep!=self.rep:raise ValueError('OLD_REPETITION')
        if proc.pending is not j:raise ValueError('EXPIRED_OR_WRONG_JOB')
        if not j.rest:
            if receive(proc,j,max(0,(until-now())*1e-9)):
                qualify(j)
                return True
            return False
        if self.drop:
            if not select.select([proc.link.sock],[],[],max(0,(until-now())*1e-9))[0]:return False
            x=proc.link.try_recv()
            if x is None:return False
            if (x['pid']!=proc.link.pid or (x['token']['request'],x['input_sha'])!=self.drop):
                raise ValueError('WRONG_DISCARD')
            self.events.append(dict(kind='discard',idx=self.drop[0],at=now()))
            self.drop=None
            issue(proc,j)
        if not select.select([proc.link.sock],[],[],max(0,(until-now())*1e-9))[0]:return False
        j.rx=mark();a=proc.link.try_recv();j.unpack=mark()
        if a is None:return False
        accept(proc,j,a)
        if self.check:audit_rest(j,self.matches)
        return True

    def advance(self,j):
        if j.z['token']['rep']!=self.rep or j.f.rep!=self.rep:raise ValueError('OLD_REPETITION')
        close_job(self.proc,j)
        self.job=None;self.p=j.plan
