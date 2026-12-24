"""Single-frame TASK computation. No authority to publish, install or acknowledge."""
from types import SimpleNamespace as Box
from common import P, rt, lab, tier3, np, require, now, cpu, store
import prepared
from preparation import robot_bytes
from rep_grid import validate_index
from task_cpp_adapter import bind, Native, task_core
from traction_mpc_stage5.human_waypoint_shadow import HumanWaypointShadowCommand

class Assets:
    def __init__(self):
        t,u=now(),cpu()
        p=lab.sensor_plant()
        h=rt.HumanWaypointMPCShadowContractV1(lab.spec,lab.mo,lab.alloc)
        self.robot=robot_bytes(p._measured_robot_model)[0]
        sup=lab.Stage5LoadedTrackBrakeSupervisor()
        self.ctx=bind(Box(r=Box(track_robot=p._measured_robot_model,view_d5=p),h=h,
            d=dict(autonomous_recovery_options=lab.q0['autonomous_recovery_options'],supervisor=sup)))
        self.gains=h.position_gain,h.velocity_gain
        self.guard=sup.config
        self.finish=now()
        store('core_init.json',dict(start=t,finish=self.finish,cpu=cpu()-u,robot=self.robot))

# A flagged exceptional input runs original P1 before any command can be published.
# Unknown failures propagate. Never retry a transaction or replace a final veto.
DECLINE={'FULL_FILTER_REQUIRED','CONTROL_ENCODER'}
RECHECK={'TORQUE','MEASURED_FORCE','MEASURED_MOMENT','CLEARANCE','ROM','VELOCITY',
    'ACCELERATION','FORCE','MOMENT','PREDICTED_RESERVE','FEEDBACK_OR_GEOMETRY',
    'MOTION_ALIGNMENT','REFERENCE_HOLD_20MS_ACCELERATION_LIMIT','ACTUAL_REFERENCE_20MS_ACCELERATION_LIMIT',
    'ACTUAL_LOADED_ROBOT_TARGET_GEOMETRY_REJECTED','COMMAND_RESPONSE_WINDOW_NOT_COVERED',
    'waypoint motion-envelope history is invalid and progress is not held',
    'waypoint scheduled 20 ms motion exceeds registered acceleration limits',
    'INCREMENTAL_CLEARANCE_LOST_ALIGNED_CAUSAL_HISTORY'}

def reason(x):
    if x.mode!='TRACK':return 'SUPERVISOR_'+str(x.mode)
    # An ownership error is fatal. It is never eligible for a Python retry.
    validate_index(x.f.k,*x.grid,x.version,x.parent,x.step)
    require(x.model==351 and x.f.t==x.f.witness,'NATIVE_SOURCE')
    if not x.valid or x.stamp!=x.f.t or not abs(x.dt-.005)<1.e-9:return 'FAST_HISTORY'
    if len(x.samples)!=8 or x.samples[0][0]>x.f.t-.020+1.e-12 or x.since>x.f.t-.020+1.e-12:
        return 'REFERENCE_HISTORY'
    if len(x.response)!=4 or x.response[0]['time_s']>x.stamp-x.dt+1.e-10:return 'WRENCH_HISTORY'
    if x.f.it.sample_timestamp_s!=x.f.obs.sample_timestamp_s:return 'SAMPLE_MISMATCH'
    return None

def run_once(ext,x,j,mapped):
    why=reason(x)
    if why:return None,why
    try:
        packet=ext.pack(x,j,mapped)
        raw=task_core.compute(ext.ctx,packet)
    except (ValueError,RuntimeError) as er:
        if str(er) in DECLINE or str(er) in RECHECK:return None,str(er)
        raise
    y=ext.unpack(x,j,packet,raw)
    return (y,raw),None

def carry(y,v,mapped,elapsed):
    sf=tier3.sf
    w=v['nominal_wrench'][0]
    act,s,_,null,lam,coord,force,moment,res,exact=y.filter
    # The allocation residual is a matrix product, distinct from the filter's
    # einsum residual. Retain both original labels and the original arithmetic.
    def preview(kind):
        alloc=sf.ExecutableForceFilterBatchResult._allocation(w,s,v['allocation_matrix'],act,kind)
        return sf.Stage4ExecutableCommandPreview(alloc,y.cmd)
    nominal=preview('nominal_cuff_allocator')
    filtered=preview('executable_force_safe_unchanged')
    result=sf.ExecutableForceFilterResult(sf.SAFE_UNCHANGED,act,nominal,filtered,s,s.copy(),
                                           null,lam,coord,force,moment,res,exact,elapsed)
    return HumanWaypointShadowCommand(mapped_waypoint=mapped,desired_human_acceleration_rad_s2=y.pd[0],
        generalized_action_nm=y.pd[1],acceleration_margin_rad_s2=y.pd[2],
        motion_envelope_acceleration_rad_s2=y.pd[3],motion_envelope_history_valid=y.pd[4],
        motion_envelope_hold=y.pd[5],pd_request_limit_exceeded_diagnostic=y.pd[6],filter_result=result)

class Live(Native):
    def __init__(self,task,r):
        self.c=task
        self.ctx=r.task_assets.ctx
        self.pending=None
        self.calls=0
        self.used=0
        self.reviews=[]
        self.predictions=0
        self.checked=0
        self.rejected=None
        self.tape=[]
        a=r.task_assets
        h=task.config
        require(a.finish<task.front.E and a.robot==r.helper_sha and
            prepared.compatible(a.gains,(h.position_gain,h.velocity_gain)) and
            task.d['supervisor'].config==a.guard and task.ref_hist.window_s==.020 and
            task.d['autonomous_recovery_options']==lab.q0['autonomous_recovery_options'],'NATIVE_BIND')
        self.r=r
    def propose(self,mapped,attempt):
        t=self.c
        d=t.d
        f,p=t.f,t.plan
        z=d['monitor'].latest
        h=t.ref_hist
        require(self.pending is None and self.rejected is None,'NATIVE_REUSE')
        require(not d.get('model_transfer') and not d.get('plan_to_activate') and not d.get('startup_alignment_active')
                and d['plant'] is self.r.view_d5 and d['plant'].data.time==f.t,'NATIVE_INPUT')
        self.calls+=1
        x=Box(f=f,phase=t.phase,plan=p,parent=t.txn.parent,step=t.txn.step,version=d['task_phase_version'],
              prev=lab.command(d['last_command'],d['last_command_robot_position_m']),
              prev_s=d['last_command_source_sample_s'],prev_t=d['last_command_receipt_physics_s'],
              samples=tuple(h.samples[-8:]),since=h.valid_since,response=tuple(d['command_response_history'].rows[-4:]),
              valid=z.fast_motion_valid,stamp=z.sample_timestamp_s,dt=z.fast_alignment_interval_s,
              model=d['model_sequence'],mode=d['supervisor'].mode)
        require(x.response[-1]['receipt_index']==x.parent,'NATIVE_PARENT')
        x.grid=(t.rep,t.rep_k,t.terminal,self.r.total,self.r.wait,
                ('OUTBOUND','HOLD','RETURN').index(t.phase.value))
        # Full B/C compatibility tapes. For long sessions retain stratified
        # live packets (entry, exit, every phase change and every 100 ticks).
        if self.r.mode=='science' and (self.r.total==2 or (self.r.total>2 and
            (f.k-t.rep_k<=13 or t.terminal>=0 or (f.k-t.rep_k)%100==0 or
             t.changes and t.changes[-1]['k']==f.k))):
            x.evidence=t.clock.evidence
            x.bundle=t.map_bundle
            x.sealed=t.sealed
            x.cuff=f.cuff
            x.sensor_limits=t.resources.guard_load_limits
            self.tape.append(x)
        start=now()
        proposal,why=run_once(self,x,t.ref,mapped)
        if why:
            self.reviews.append(dict(k=f.k,phase=t.phase.value,reason=why))
            if why in RECHECK:self.rejected=why
            return None
        y,v=proposal
        self.r.read_native(d['plant'],f.meas,(v['twist'],y.cmd.robot_attachment_jacobian,v['bias']))
        if t.checkmap:
            a,b,doc=t.history_query(z.sample_timestamp_s-z.fast_alignment_interval_s,z.sample_timestamp_s,
                                   f.it.human_position_world_m)
            require(prepared.compatible(doc,y.pred[2]) and prepared.compatible(a,v['baseline'][:3])
                    and prepared.compatible(b,v['baseline'][3:]),'WEIGHTED_MISMATCH')
            self.checked+=1
        d['incremental_clearance_history_initialized']=True
        attempt['incremental_acceleration_projection']=y.inc
        attempt['clearance_feedback']=y.clearance
        h.commit(f.t,t.ref[0],t.ref[1])
        self.pending=(f.k,p,x.parent,y)
        self.used+=1
        return carry(y,v,mapped,(now()-start)/1e6),y
    def consume(self,cmd):
        t=self.c
        if self.pending is None:
            value=t.pred.predict(t.f,t.d,cmd)
            if t.f.k==t.plan.begin:
                from common import handoff
                require(handoff.reserve(value[0].v,value[0].a,t.ref),'PREDICTED_RESERVE')
            require(self.rejected is None,'NATIVE_REJECTION_DISAGREEMENT')
            return value
        k,p,parent,y=self.pending
        require(k==t.f.k and p is t.plan and parent==t.txn.parent and cmd is y.cmd,'NATIVE_OWNER')
        self.pending=None
        self.predictions+=1
        return y.pred
    def save(self):
        if self.tape:
            from common import out,pickle
            import gzip
            with gzip.open(out/'inputs.pkl.gz','wb',compresslevel=1) as h:
                pickle.dump(self.tape,h,protocol=5)
        store('core.json',dict(calls=self.calls,native=self.used,predictions=self.predictions,
              oracle=self.checked,fallback=len(self.reviews),reasons=self.reviews))
