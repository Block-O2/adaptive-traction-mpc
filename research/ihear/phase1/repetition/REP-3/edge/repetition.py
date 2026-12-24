"""Session-owned transitions. No actuator port, new plant or history initialization."""
from common import (Box, lab, np, rt, require, upper, planner, revised, now, study,
                    handoff, store, table, pickle)
import prepared as pr
import kernels
import rep_grid


class CommitScope:
    """Only the terminal flags of an intermediate commit are repetition-local."""
    def __init__(self,w):
        require(w.active and getattr(w,'end_ns',None) is None,'NOT_ACTIVE')
        self.plant,self.runtime,self.clock=w.plant,w.runtime,w.clock
        self.active,self.end_ns=w.active,None


def static_outbound(s):
    """Worker only. An actually solved bottom polynomial, no future samples."""
    x=s.sample(0.)
    ph=upper.Phase(x.q_rad,upper.go)
    ref=kernels.mount(kernels.reference,upper.__dict__)(x,upper.OUT)
    geometry=kernels.mount(kernels.geometry,upper.inspect_candidate.__globals__)
    ev,lower,proof=geometry(ref,upper.sch,upper.lim,ph.sign)
    return dict(key=lab.model_key(upper.belief,ev),base=s.digest,ref=ref,lower=lower,
                proof=proof,limits=pickle.dumps((upper.lim,ph.sign),5),bundle=pr.inside_plan(ref,True))


def seam(a,b):
    require(np.array_equal(a,b) and not np.any(a[1:]),'BOTTOM_C2')


def fresh(t,f,p,launch):
    """Re-certify against this frame. Only immutable geometry and maps are reusable."""
    x=p.x(f.k)
    phase=upper.OUT if launch else upper.RET
    ph=upper.Phase(x.q_rad,upper.go) if launch else p.coords
    template=t.bottom
    require(template is not None and template['base']==p.s.digest and
            template['key']==lab.key==p.packet.key and p.phase is upper.RET and
            p.kind=='rest' and p.lease.end==t.step(f.k) and p.valid(f.k-1) and
            rt.in_original_terminal_box(lab.spec,x.q_rad,lab.spec.start_return_target_rad),'BOTTOM_OWNER')
    if launch:
        s=template['ref']
        bundle=template['bundle']
        lower,proof=template['lower'],template['proof']
        require(pickle.dumps((upper.lim,ph.sign),5)==template['limits'],'BOTTOM_DIRECTION')
    else:
        s=p.s
        bundle=t.map_bundle
        lower=p.row['checks']['model_gap_lower_m']
        proof=p.row['checks']['end_state_geometry']
    seam(lab.jet(p.x(f.k-1)),lab.jet(x))
    seam(lab.jet(x),lab.jet(s.sample(0.)))
    require(s.candidate.phase is phase and planner.channel.identity(s)==s.digest==bundle[0]
            and bundle[1]==pr.mapper_id and len(bundle[2])==1,'BOTTOM_MAP')
    def certify(path,scheduler,belief,ls,sign):
        require(path is s and scheduler is upper.sch and ls is upper.lim and
                belief is upper.belief and np.array_equal(sign,ph.sign) and
                lab.model_key(belief,scheduler.clearance_evaluator)==lab.key,'BOTTOM_MODEL')
        return scheduler.clearance_evaluator,lower.copy(),proof.copy()
    inspect=kernels.mount(kernels.inspect_candidate,upper.inspect_candidate.__globals__,certify=certify)
    def obtain(point,target):
        require(point is x and target is phase,'BOTTOM_ANCHOR')
        return s
    current=kernels.mount(kernels.stationary,upper.__dict__,obtain=obtain,inspect_candidate=inspect)
    proc=t.up.proc
    proc.counter+=1
    q=current(x,f,phase,ph,proc.counter,f.k,None if launch else p)
    q.row['outbound_entry']=launch
    require(q.valid(f.k) and q.lease.request>p.lease.request and q.begin==q.source==f.k and
            q.packet.source==q.row['source_s']==f.t and q.lease.model==p.lease.model==lab.key and
            q.origin==(f.k if launch else p.origin) and
            q.row['origin_capture_ns']==(f.capture if launch else p.row['origin_capture_ns']),'BOTTOM_SOURCE')
    seam(lab.jet(x),lab.jet(q.x(f.k)))
    require(handoff.context(f,q) and handoff.reserve(f.obs.as_array()[2:],f.slow,lab.jet(x)),'BOTTOM_GATE')
    t.map_bundle=bundle
    t.sealed=revised.version(q)
    t.actual_req=f.capture
    t.up.p=q
    t.entries.append(dict(k=f.k,source=f.k,capture=f.capture,created=now(),idx=q.lease.request,
                     phase=phase.value,launch=launch,rep=t.rep+int(launch),prior=p.lease.request,
                     digest=q.s.digest,origin=q.origin,prior_digest=p.s.digest,checks=q.row['checks'],
                     prior_jet=lab.jet(x),jet=lab.jet(q.x(f.k)),begin=q.lease.begin,end=q.lease.end))
    return q


def retire(t,f,p):
    u=t.up
    require(u.drop is None and u.rep==t.rep,'UNRESOLVED_RESPONSE')
    j=u.job
    if j is None:
        require(u.proc.pending is None,'ORPHAN_JOB')
        return
    require(j.base is p and j.phase is upper.RET and j.rest and j.z['token']['rep']==t.rep
            and j.b==t.boundary and u.proc.pending is j,'RETURN_JOB')
    u.closed.append(dict(source=j.f.k,idx=j.idx,b=j.b,k=f.k,why='REPETITION_COMPLETE',
                         at=now(),rep=t.rep,verified=j.plan is not None))
    if j.plan is None:t.discard=j
    upper.close_job(u.proc,j)
    u.job=None


def check_discard(j,answer,pid):
    require(answer['pid']==pid and answer['input_sha']==j.sha and answer['token']==j.z['token']
            and answer['token']['request']==j.idx and 'error' not in answer,'WRONG_RETURN_DISCARD')


def drain(t,f):
    if t.discard is None:return
    j=t.discard
    link=t.up.proc.link
    answer=link.try_recv()  # never block the physics thread for an obsolete review
    if answer is None:
        require(f.k<t.boundary,'RETURN_RESPONSE_LATE')
        return
    check_discard(j,answer,link.pid)
    t.up.events.append(dict(kind='retired_return',k=f.k,idx=j.idx,at=now(),rep=t.rep))
    t.discard=None


def identity(t):
    d=t.d
    return (t.actual.data._address,t.actual.model._address,id(t.actual),id(t.engine),id(t.w),
            id(t.up.proc),id(t.slot),id(t.sensor),id(t.shared),id(t.ref_hist),id(t.config),id(t.belief),
            *(id(d[k]) for k in ('measurement_layer','observer','monitor','command_response_history',
                                  'allocator','model','supervisor','authority')))


def snapshot(t,f,event):
    keys=identity(t)
    if not t.links:t.owners=keys
    closing=event=='COMPLETE' and t.rep==t.resources.total
    require(keys==t.owners and t.w.active== (not closing) and not t.slot.revoked and not t.slot.unknown
            and t.w.active_receipt_index==t.d['command_response_history'].rows[-1]['receipt_index']
            and t.w.steps==f.native_step and not getattr(t.w,'owner_revoked',False),'SESSION_IDENTITY')
    t.links.append(dict(event=event,k=f.k,rep=t.rep,step=t.w.steps,capture=f.capture,time=f.t,
                  parent=t.w.active_receipt_index,identity=keys,history=len(t.ref_hist.samples),
                  response=len(t.d['command_response_history'].rows),measurements=len(t.w.samples),
                  model=t.d['model_sequence'],version=t.d['task_phase_version'],jet=lab.jet(t.up.p.x(f.k))))


class Repetitions:
    def init_repetitions(self):
        self.rep,self.rep_k,self.rep_t=1,0,self.start_t
        self.terminal=-1
        self.bottom=self.discard=None
        self.completed,self.entries,self.links=[],[],[]
        self.archived_clocks=[]
        self.boundary_snapshots=[]
        self.first_change=None
        self.bridge_end=-1
        self.science_anchor=None
        require(self.start==rep_grid.START and self.first==rep_grid.FIRST and
                self.w.phase_records[-1]['limit_s']==30.,'FROZEN_TASK_GRID')

    def complete_rep(self,f,p,projection,record,ready_ns):
        final=self.rep==self.resources.total
        self.completed.append(dict(rep=self.rep,start=self.rep_k,k=f.k,step=self.w.steps,
                              ready_ns=ready_ns,committed_ns=now(),projection=projection,commit=record,
                              final=final,parent=self.w.active_receipt_index,owner=p.lease.request))
        snapshot(self,f,'COMPLETE')
        import segments
        segments.snapshot(self,f,'T')
        if final:return
        self.eligibility(p)
        require(self.terminal==-1 and p.phase is upper.RET and p.valid(f.k) and
                p.kind=='rest' and self.w.active and getattr(self.w,'end_ns',None) is None,'NONSTATIONARY_END')
        self.terminal=f.k
        self.boundary=(p.lease.end-self.start)//20
        self.next_k=self.boundary+self.resources.wait
        require(f.k<self.boundary<=f.k+10 and self.step(self.boundary)==p.lease.end,'LEASE_RIGHT')
        self.completed[-1].update(B=self.boundary,next_k=self.next_k)
        self.w.set_phase('INTER_REPETITION',(self.next_k-f.k)*.005)
        self.bridge_end=self.next_k+12
        self.science_anchor=(f.k,f.capture)
        retire(self,f,p)

    def bridge(self,f,p):
        k=f.k
        drain(self,f)
        self.eligibility(p)
        require(self.terminal<=k<=self.next_k and self.up.proc.pending is self.up.job is None and
                self.w.active and self.slot.item is None and not self.slot.unknown,'BOUNDARY_ORDER')
        r=self.w.applied_commands[-1]
        require(r['ack_ns']<=self.begin and r['receipt_index']==self.first+k and r['native_steps']==0
                and r['lease_sha']==p.s.digest and r['lease_id']==p.lease.request,'BOUNDARY_ACK')
        seam(lab.jet(p.x(k)),np.array([r['q_ref_rad'],r['dq_ref_rad_s'],r['stage1g_reference_acceleration_rad_s2']]))
        z=f.obs.as_array()
        state=rt.start_episode(lab.spec,z[:2],z[2:],f.slow,acceleration_authority_valid=True)
        if k==self.terminal+1:snapshot(self,f,'NEXT_SAMPLE')
        if k<self.boundary:return p
        if k==self.boundary:snapshot(self,f,'LEASE_END')
        if self.step(k)<p.lease.end:return p
        launch=k==self.next_k
        q=fresh(self,f,p,launch)
        if launch:
            self.event['handover_start_ns']=now()
            self.rep+=1
            self.rep_t,self.rep_k,self.terminal=f.t,k,-1
            self.up.rep=f.rep=self.rep
            # Old dwell / arrival samples remain auditable. Do not reclaim
            # thousands of nested objects on the source-to-write path.
            self.archived_clocks.append(self.clock)
            self.clock=study.Task()
            self.clock.st=state
            self.d['task_phase_version']+=1
            self.d['stage1g_phase']=upper.OUT
            self.w.set_phase('TASK',30.)
            self.bottom=None
            snapshot(self,f,'ENTRY')
            self.event['handover_end_ns']=now()
        return q

    def save_repetitions(self):
        store('boundary_values.json',self.boundary_snapshots)
        store('repetitions.json',self.completed)
        store('bottom.json',self.entries)
        store('continuity.json',self.links)
        for i,c in enumerate([*self.archived_clocks,self.clock]):
            store(f'phase_{i+1:02}.json',dict(rep=i+1,arrival=c.clock.arrival_evidence,dwell=c.clock.evidence))
        if self.completed:
            z=self.completed[-1]
            store('completion.json',dict(projection=z['projection'],commit=z['commit']))
        store('rep_config.json',dict(repetitions=self.resources.total,extra_ticks=self.resources.wait,
              grid_origin=self.start,phase_limits=self.w.phase_records,
              goal=lab.spec.outbound_goal_target_rad,home=lab.spec.start_return_target_rad,
              hold=lab.spec.hold_duration_s,model=self.d['model_sequence']))
