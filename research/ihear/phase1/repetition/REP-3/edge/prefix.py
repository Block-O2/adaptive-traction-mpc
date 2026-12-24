from __future__ import annotations
from common import Box, H, Miss, P, W, capture_original, ceil_grid, contextmanager, copy, cpu, ctypes, guard6, lab, math, mujoco, native_prepare, now, np, out, patch, pickle, replace, require, rigid, rt, speed, store, worker, sys, table, tier3, tier4, types, until
from admission import Boundary, completed_predecessor, restore, signature, snapshot, true_delta, verify_active
from preparation import A, DeferJSON, Paper, Q, S, V, direct_apply, exactjet, key, present, robot_bytes, same_projection, seal, source_key, vector
from native_lane import Engine, NativeWatch, offer, setup, take

import prepared as pr
from prepared import compatible
import phase_jobs as pj
import native_lane as span
from episode import start
from sensors import RobotCuffSensor
from task import witness,pinned,bind
class Front:
    native_ref = None
    native_tail = True
    worker_selection = True
    prechecked = True
    leads = (4, 8)
    check = False
    c1b = True
    reserve_steps = 1

    def preassemble(self,h,b,c):
        self._contextprep_preassemble(h,b,c)
        self.resources.pair_with(c.envelope)

    def _contextprep_preassemble(self,h,b,c):
        self._bindearly_preassemble(h,b,c)
        r=self.resources;p=self.p;w=self.w;d=w.runtime
        # No real-time command, writer, step, supervisor, task state or grant.
        # Only resolve static geometry, same constants as ScientificGuard.
        g=P.ScientificGuard.__new__(P.ScientificGuard)
        g.plant=p;g.wall=w;g.spec=self.tspec;g.env=c.envelope;g.config=self.conf
        g.rom=np.array(g.spec.q_bounds_rad).copy()
        g.rom[:,0]=np.maximum(g.rom[:,0],d['model'].q_min_rad)
        g.rom[:,1]=np.minimum(g.rom[:,1],d['model'].q_max_rad)
        g.ids=[p.model.geom(k).id for k in g.parts]
        g.size=p.model.geom_size[g.ids,:2]
        g.capsules=p.model.geom_type[g.ids]==mujoco.mjtGeom.mjGEOM_CAPSULE
        r.layout=g; r.view=None
        r.frozen_prep=pr.seal(g.rom,g.spec,d['model'])
        r.guard_load_limits=g.config['cuff_force_limit_n'],g.config['cuff_moment_limit_nm']
        r.pre_watch=NativeWatch(g,r.fun,1,False)
        require(bytes(r.pre_watch.data)==bytes(self.engine.watch),'PREPARED_NATIVE_DATA')
        r.case0=d['measurement_layer'].case
        r.view=RobotCuffSensor(p,r.case0)
        self.e['setup_layout']=now()

    def _bindearly_preassemble(self,h,b,c):
        self._early_preassemble(h,b,c)
        r=self.resources
        key=lab.model_key(b,c);r.entry_id=pr.config_id(h)
        def verify(loc,belief):
            require(loc['runtime']['contract'] is h and loc['clearance'] is c and b is belief,'MODEL_IDENTITY')
            z,g=r.sealed_roots
            cur=(h.spec,h.human_model,h.cuff_allocator,b,c.shank_contract,c.envelope,c.use_monotonic_certificate,h.position_gain,h.velocity_gain)
            require(len(z)==len(cur) and all(i is j for i,j in zip(z,cur)) and guard6.same(g),'BOUND_INPUT_CHANGED')
            if r.oracle:require(key==lab.model_key(b,c) and r.entry_id==pr.config_id(h),'ENTRY_ORACLE')
            return key
        r.entry_keys=verify
        self.e.update(ready_keys_ns=now())

    def _early_preassemble(self,h,b,c):
        # Never issue an owner or evaluate a TASK decision in this callback.
        t=now()
        roots=(h.spec,h.human_model,h.cuff_allocator,b,c.shank_contract,c.envelope,c.use_monotonic_certificate,h.position_gain,h.velocity_gain)
        self.resources.sealed_roots=roots,pr.seal(*roots)
        self.e.update(prebuilt_ns=now(),prebuild_cost=now()-t)

    def save(self):
        try:self._constantsonly_save()
        finally:
            r=self.resources
            if hasattr(r,'margins'):
                rigid.RigidTableReferenceEnvelopeV1.margins=r.restore_geom
                store('rigid.json',r.margins)
                if 'oracle' in sys.argv:require(r.margins['rechecked']==r.margins['fast'],'AUDIT_GAP')

    def _constantsonly_save(self):
        self._packet_save()
        store('offline_pose.json',dict(**self.assembly,uniform_history=self.tail_savings))
        if hasattr(self,'transition'):store('transition.json',self.transition.info)

    def _packet_save(self):
        self._initsame_save()
        if hasattr(self,'initial_maps'):store('bridge_activation.json',self.initial_maps)

    def _initsame_save(self):
        self._mappings_save()
        r=self.resources
        if hasattr(r,'helper_sha'):
            store('jacobian.json',dict(signature=r.helper_sha,hits=r.robot_same,checked=r.robot_checked,other=r.robot_miss))

    def _mappings_save(self):
        self._probejoin_save()
        r=self.resources
        store('shape.json',dict(matches=r.ops.hits,pairs=r.ops.r_.count,copies=r.boundary_calls,
            audit=r.ops.audit,actually_compared=r.verified,limits=r.torque_hits))

    def _probejoin_save(self):
        self._reportnative_save()
        if not hasattr(self,'nativeinfo'):return
        lib=self.resources.lib
        fn=lib.joined_stats;fn.argtypes=[ctypes.c_int];fn.restype=ctypes.c_longlong
        same,verified,full=map(fn,range(3))
        store('joined.json',dict(reuse=same,checked=verified,unchanged=full,done=self.counted_steps(),world=self.w.steps))
        require(same+full==self.counted_steps() and (not self.nativeinfo['mirror'] or same==verified),'PHYSICAL_LINK')

    def _reportnative_save(self):
        try:self._bindearly_save()
        finally:
            if hasattr(self,'nativeinfo'):
                lib=self.resources.lib
                fn=lib.refresh_stats;fn.argtypes=[ctypes.c_int];fn.restype=ctypes.c_longlong
                stats=dict(zip(('reuse','fallback','mismatch'),map(fn,range(3))))
                lib.discard_debug_data.argtypes=[]
                lib.discard_debug_data.restype=None
                lib.discard_debug_data()
                store('dynamics.json',dict(**self.nativeinfo,**stats,steps=self.counted_steps(),world=self.w.steps))
                require(stats['reuse']+stats['fallback']==self.counted_steps() and not stats['mismatch'],'DYNAMICS_REFRESH')

    def _bindearly_save(self):
        self._withport_save()
        r=self.resources
        store('entry_checks.json',dict(comparisons=r.oracle,wrench_calls=r.wrench_checks,prebuilt=hasattr(r,'entry_keys'),
                initial_native=r.native_entry))

    def _withport_save(self):
        self._oneprefix_save()
        r=self.resources
        if hasattr(r,'tx'):
            store('port.json',dict(control=1,frames=self.w.steps,oracle=r.oracle,verified=r.writer_verified))

    def _oneprefix_save(self):
        self._boundarycheck_save()
        if hasattr(self,'nsingle'):
            store('prefix_oneshot.json',dict(reads=self.nsingle,compared=self.extra_reads,late_reuses=self.repeat_estimates))

    def _boundarycheck_save(self):
        if getattr(self,'pending_refused',False) and not getattr(self,'park_started',False):
            w=self.w
            r=w.applied_commands[w.active_receipt_index]
            require(not self.entered and w.active_receipt_index==len(w.applied_commands)-1
                and r['native_steps']==20 and w.steps==r['effect_step']+20 and not self.unconfirmed and
                np.array_equal(r['command_torque_nm'],self.p.data.ctrl[self.p.actuator_ids]),'ILLEGAL_PROMOTION')
            store('edge_denial.json',dict(status='DENIED',world_end=w.steps,parent=w.active_receipt_index,
                reason=w.runtime['stage1g_owner_revoked'],task_issued=False,unknown=self.unconfirmed,added_steps=0))
        if getattr(self,'edge_checks',None):
            for row in self.edge_checks:
                stage=next(e for e in self.events if e['s']==row['source'])
                row.update(confirmed=stage.get('ack_ns'),installed=stage.get('installed_ns'),
                     steps_consumed=(self.w.applied_commands[row['parent']+1]['native_steps'] if stage.get('ack_ns') else 0))
                require(not row['confirmed'] or row['decision']=='ELIGIBLE' and
                     row['allowed_ns']<=row['installed']<=row['confirmed'],'EDGE_HISTORY')
            store('edge_checks.json',self.edge_checks)
        self._both_save()

    def _both_save(self):
        self._frontc1_save()
        table('prefix_jobs.csv',self.jobs)
        store('previews.json',self.previews)

    def _frontc1_save(self):
        if hasattr(self,'unconfirmed'):
            store('front_writer.json',dict(unknown=self.unconfirmed,unused_staged=self.buffer is not None,physical_lane='one',
                          activation_setting='actual C1b availability; final interlock before first simulation step'))
        self._parallelfront_save()

    def _parallelfront_save(self):
        return self._prefix_save()

    def _prefix_save(self):
        if not hasattr(self,'E'):return
        n=self.length if hasattr(self,'length') else self.w.steps
        table('front.csv',self.events)
        store('front.json',dict(m=self.m,mode=self.mode,epoch=self.E,error=self.failed,task=self.entered,n=n,
               applied=(self.events[-1]['old'] if self.entered else self.w.active_receipt_index),
               active_at_session_end=self.w.active_receipt_index,rc=self.engine.block.result,monitor='native_all_steps'))
        np.save(out/'front_time.npy',self.clock[:n])
        if self.engine.block.result==0:
            np.savez_compressed(out/'front.npz',data=self.rec[:n,:37])

    def execute_interval(self,d,**kw):
        """Validate the request before overlapping numerical feedback with the parent span."""
        if kw['actuation_enabled']:
            require(self.native_ref is None,'NESTED_PREFIX')
            c=kw['candidate']
            self.native_ref=(kw['observation'],c.q_waypoint_rad,c.dq_waypoint_rad_s)
        try:
            validator=d.get('activation_validator')
            req=d.get('plan_to_activate')
            if validator is None or not req:return self._advance_feedback(d,**kw)
            check=validator()
            d['activation_validator']=lambda:check
            try:
                require(check['feasible'] and d['plan_to_activate'] is req,'PRECHECK_FAILED')
                return self._advance_feedback(d,**kw)
            finally:
                if d.get('activation_validator'):d['activation_validator']=validator
        finally:
            if kw['actuation_enabled']:self.native_ref=None

    def _advance_feedback(self,d,**kw):
        if not kw['actuation_enabled'] or (d.get('activation_validator') is not None and not self.prechecked) or d.get('suffix_splice_apply_guard'):
            return self._feedback(d,**kw)
        self.begin(d,self.m)
        try:
            v=self._feedback(d,**kw)
            require(not self.engine.active and np.array_equal(d['last_execution_attempt']['last_actual_robot_tau_nm'],
                    v[0].joint_torque_command_nm),'UNCONSUMED_MOTION_OR_TRACE')
            return v
        finally:
            if self.engine.active:self.finish()

    def _feedback(self,d,**k):
        oldmodel=speed.mo,speed.alloc,tier3.mo
        speed.mo=tier3.mo=d['model'];speed.alloc=d['allocator']
        x=np.cross
        np.cross=P.accel.cross
        require(speed.event is None,'NUMERIC_REENTRY')
        speed.event={}
        try:
            if self.transition.ask:self.transition.capture(d['contract'],k,self.e['s'])
            return self.scoped(d,**k)
        finally:
            speed.event=None;np.cross=x
            speed.mo,speed.alloc,tier3.mo=oldmodel

    @contextmanager
    def install(self):
        self.prepare_cold()
        ref=Q.sample
        ev=S.evaluate
        def sample(schedule,t):
            value=exactjet(schedule,t,ref)
            if self.check:require(np.array_equal(vector(value),vector(ref(schedule,t))),'EXACT_HERMITE')
            self.matches+=1
            return value
        def screen(o,b,c,s):
            result=ev(o,b,c,s)
            self.atom=(source_key(b,c,s,o),pickle.dumps(result,protocol=5))
            return result
        self.scoped=lab.tick42.scoped(rt._execute_interval)
        self.prepare_veto()
        worker.apply_arm(5)
        try:
            with patch.object(Q,'sample',sample),patch.object(S,'evaluate',screen),patch.object(rt,'validate_activation',self.activate):
                yield
        finally:
            worker.apply_arm(0)
            self.paper.save()
            store('reuse_prefix.json',dict(exact_samples=self.matches,static=self.reuses,
                  sampler=str(ref),compared=self.check))

    def apply(self,w,c,write,commit,r,kw):
        require(self.native_ref is not None,'NO_SOURCE_CANDIDATE')
        bind(r,*self.native_ref)
        return self._binding_apply(w,c,write,commit,r,kw)

    def _binding_apply(self,w,c,write,commit,r,kw):
        ref=witness(w,c,r,self.e,self.strict,False)
        value=self._both_apply(w,c,write,commit,r,kw)
        pinned(w,r,ref,self.e['ack_ns'])
        return value

    def _both_apply(self,w,c,write,commit,r,kw):
        # Equivalent phase-reserve test using actual integration position.
        d=w.runtime
        if d.get('plan_to_activate') and d.get('activation_validator'):
            v=d['activation_validation']
            require(v['feasible'] and w.plant.data.time+v['schedule_duration_s']<=v['phase_deadline_physics_s']+1e-12,
                  'ACTUAL_REMAINING_PHASE_TIME')
        return self._frontc1_apply(w,c,write,commit,r,kw)

    def _frontc1_apply(self,w,c,write,commit,r,kw):
        e=self.e;d=w.runtime;prev=d['last_command']
        require(not self.engine.active and self.buffer and not self.unconfirmed and w.active and not w.limit_violations
              and w.active_receipt_index==e['old']==r['parent'] and r is w.applied_commands[-1] and
              not r['applied'] and r['effect_step']==w.steps and r['source_capture_ns']==e['source_ns'] and
              w.steps==e['s']+self.m and not d.get('stage1g_owner_revoked') and
              self.buffer[0] is c and signature(c)==self.buffer[1] and
              np.array_equal(r['command_torque_nm'],c.joint_torque_command_nm) and
              e['available_ns']<=e['restore_ns']<=self.clock[w.steps-1,1]<=e['parent_end'],'PREFIX_FINAL')
        if self.strict:
            require(0<=e['deadline']-e['available_ns']<=H and
                  now()-e.get('plan_source',e['source_ns'])<100000000 and
                  e['deadline']-e['source_ns']<=100000000,'EXPIRED_BEFORE_COMMIT')
        if e.get('terminal_pending'):
            require(e['parent_end']<=e['veto_ns']<=e['prepared_ns'] and c is self.buffer[0],'EDGE_COMMIT')
        self.unconfirmed=True
        e['permitted_ns']=now()
        restore(self.p,self.buffer[2]);self.buffer=None
        e['installed_ns']=now()
        require(np.array_equal(c.joint_torque_command_nm,self.p.data.ctrl[self.p.actuator_ids]),'NOT_INSTALLED')
        if not self.strict:
            r.update(apply_ns=e['installed_ns'],conservative_activation_ns=e['installed_ns'],host_write_minus_effective_grid_ns=0)
        r.update(applied=True,owner_commit_host_ns=now(),installed_ns=e['installed_ns'],permit_ns=e['permitted_ns'],
            sensor_age_at_apply_ms=1000*(self.p.data.time-r['source_sample_time_s']),
            host_sensor_age_at_apply_ms_profile=(r['apply_ns']-r['source_capture_ns'])/1e6)
        w.active_receipt_index=r['receipt_index']
        if commit:commit(r)
        require(w.active_receipt_index==e['old']+1 and d['last_command'] is c and
                d['command_response_history'].rows[-1]['receipt_index']==w.active_receipt_index,'PREFIX_COMMIT')
        self.unconfirmed=False
        r['return_ns']=now()
        e.update(ack_ns=now(),active=w.active_receipt_index)
        if self.pace and e['ack_ns']>e['deadline']:e['internal_ack_late_ns']=e['ack_ns']-e['deadline']
        if e['stage']!='COMMISSIONING' and 'veto_ns' not in e:
            if self.pace:until(e['deadline'])
            if not hasattr(w,'veto'):w.veto=Boundary(w)
            self.read_veto(w.veto,w,prev)
            e['veto_ns']=now()
        return r

    def stage(self,c,e,i,D,w):
        try:return self._withport_stage(c,e,i,D,w)
        finally:
            if self.resources.tx.rc==5:self.unconfirmed=True

    def _withport_stage(self,c,e,i,D,w):
        if not e.get('offered_ns'):
            # The original synchronous entry (no worker dispatch) is independent.
            return self._frontc1_stage(c,e,i,D,w)
        e['prewrite_ns']=self.resources.tx.ready
        img,fp=take(self,w,c,e,D if self.pace else 0,0,self.E,self.reject)
        self.buffer=c,fp,img

    def _frontc1_stage(self,c,e,i,D,w):
        p=self.p;prior=snapshot(p)
        e.update(prewrite_ns=now(),stage_step=w.steps)
        if self.pace:
            until(D-H+1)
            if now()>D:self.reject('NO_NATIVE_WRITE_WINDOW')
        e['writer_ns']=now()
        try:
            p.apply_executable_command(c)
            A=now();e['available_ns']=A
            self.buffer=(c,signature(c),snapshot(p))
            require(np.array_equal(c.joint_torque_command_nm,self.buffer[2][0][p.actuator_ids]),'PRELOAD_MISMATCH')
            if self.pace:
                n,q=ceil_grid(self.E,A,w.steps)
                e.update(target=n,quantization_ns=q)
                if n!=i+self.m or not 0<=q<=H:self.reject('NO_CONTINUOUS_COVERAGE')
        finally:
            restore(p,prior);e['restore_ns']=now()

    def prepare_cold(self):
        self._both_prepare_cold()
        self.assembly={}
        self.json_off=DeferJSON()
        self.tail_savings=[]
        save=self.paper.save
        def commit():
            self.json_off.flush(self.paper)
            save()
        self.paper.save=commit

    def _both_prepare_cold(self):
        self._cold_prepare_cold()
        self.jobs=[];self.previews=[]
        self.oracle=lab.sensor_plant() if self.check else None

    def _cold_prepare_cold(self):
        self.paper=Paper()
        self.reuses=[];self.matches=0
        self.atom=None

    def offline_pose(self,d,spec):
        t=now()
        require(not d.get('wall_session'),'AFTER_EPOCH')
        a=self.asset_belief
        h=rt.HumanWaypointMPCShadowContractV1(spec,a.human_model(),d['allocator'])
        c=rt._candidate("recovery_prior_support",rt.TaskPhase.RETURN,
                   np.asarray(spec.start_return_target_rad,dtype=float),np.zeros(2),spec,
                   rt.WaypointExecutionContext.ACTIVE_RECOVERY)
        self.shape_contract=h
        self.pose=h.prepare(c).reference.world_from_cuff
        self.pose_key=seal((a,spec,h.cuff_allocator,c,self.pose))
        self.assembly.update(start=t,ready=now(),signature=self.pose_key.hex())

    def pose_for(self,h,c,a):
        require(a is self.asset_belief and h.cuff_allocator is self.shape_contract.cuff_allocator and
             h.spec is self.shape_contract.spec and self.assembly['ready']<=self.E,'WRONG_OFFLINE_ASSET')
        same=self.pose_key==seal((a,h.spec,h.cuff_allocator,c,self.pose))
        self.assembly.update(reused=same,epoch=self.E,current=now(),compared=self.crosscheck)
        if not same:return h.prepare(c).reference.world_from_cuff
        if self.crosscheck:require(compatible(self.pose,h.prepare(c).reference.world_from_cuff),'START_POSE')
        return self.pose

    def tail_check(self,trace,emitted,duration):
        # The stationary test is a maximum of four per-row terms. If the
        # emitted rows match exactly, evaluate that term once for each of the
        # two required endpoints. Still verify every trace q,dq,ddq.
        def token(r):
            p=r['pose']
            a=p.translation,p.rotation,r['twist']
            if any(type(x) is not np.ndarray or x.dtype!=np.float64 for x in a):return None
            return r['mode'],tuple((x.shape,x.tobytes()) for x in a)
        z=token(emitted[-1]) if emitted else None
        if len(emitted)<=2 or not z or any(token(v)!=z for v in emitted[:-1]):
            self.tail_savings.append(False)
            return self._compact_tail_check(trace,emitted,duration)
        self.tail_savings.append(True)
        result=self._compact_tail_check(trace,emitted[-2:],duration)
        result['emitted_pose_samples']=len(emitted)
        if self.crosscheck:require(result==rt.stationary_emitted_boundary(trace,emitted,duration),'STATIONARY_DIFF')
        return result

    def _compact_tail_check(self,trace,emitted,duration):
        # Native sensor times are strictly increasing at 5 ms. Require coverage
        # before using the suffix; use the entire original function otherwise.
        k=int(math.ceil(duration/.005))+3
        ok=len(trace)>k and trace[-k]['time_s']<trace[-1]['time_s']-duration-1.e-10
        result=rt.stationary_emitted_boundary(trace[-k:] if ok else trace,emitted,duration)
        if self.check:
            require(result==rt.stationary_emitted_boundary(trace,emitted,duration),'STATIONARY_WINDOW')
        return result

    def preview_packet(self,mapped,end,**kw):
        c=mapped.candidate
        require(kw['target_observation'].sample_timestamp_s==kw['measurement'].sample_time_s==kw['plant'].data.time
            and c.label==kw['label']+'_activation_preview' and compatible(c.q_waypoint_rad,kw['reference_q'])
            and compatible(c.dq_waypoint_rad_s,kw['reference_dq']),'BRIDGE_KEY')
        val=pj.measured(mapped,**kw)
        if self.crosscheck:
            require(compatible(kw['bridge'].endpoint_jumps(),end) and compatible(pj.preflight(**kw),val),'ACTIVATION_PREVIEW_DIFF')
        self.initial_maps.append(dict(s=self.w.steps,sample_time_s=kw['measurement'].sample_time_s,
            label=kw['label'],compared=self.crosscheck,**val))
        return val

    def promotion(self,mapped,h,c,segment,t,q,v,a,other):
        require(t==0 and segment['bridge'] is not None and h.human_model is other.human_model
            and h.cuff_allocator is other.cuff_allocator and h.spec is other.spec and self.w.steps==self.initial_maps[-1]['s'],
            'ACTIVATION_BINDING')
        h._validate_candidate(c)
        x=mapped.candidate
        require(compatible(replace(x,label=c.label),c) and compatible(q,c.q_waypoint_rad)
          and compatible(v,c.dq_waypoint_rad_s) and not np.any(a),'ACTIVATION_REFERENCE')
        m=replace(mapped,candidate=c)
        if self.crosscheck:
            base=rt._run_dev_a_active_recovery.__globals__['mapped_with_bridge'](h.prepare(c),c,q,v,a,segment['bridge'],t)
            require(compatible(base,m),'BRIDGE_PROMOTION')
        return m

    def boot(self,w,d):
        self.w=w;self.p=p=d['plant']
        self.watcher=span.initial(p)
        self.hcount=len(p.interface_history)
        self.started=now()
        p=self.p
        self.view=copy.copy(p);self.view.data=Box(time=0.)
        self.view.apply_executable_command=p.apply_executable_command
        self.engine=Engine(self.lib,self.watcher,p,self.rec,self.clock,True)
        self.joined=0;self.issued=0
        self.buffer=None;self.unconfirmed=False
        self.motion_dropped=False
        self.rec.fill(0.);self.clock.fill(0)
        require(self.m==20,'UNSHARED_SENSOR_PHASE')
        self.crosscheck='oracle' in sys.argv
        self.nsingle=0;self.extra_reads=0;self.repeat_estimates=0
        self.pending_event=None
        setup(self.p,self.resources)
        m=d['plant'].model
        self.nativeinfo=dict(sensor=m.nsensor,plugin=m.nplugin,geom=m.ngeom,enable=int(m.opt.enableflags),
                     mirror='mirror' in sys.argv,opt_step=m.opt.timestep,integrator=int(m.opt.integrator))
        p=self.p;r=self.resources
        a,b=p._measured_robot_model,p._control_velocity_robot_model
        x=robot_bytes(a);y=robot_bytes(b)
        require(a is not b and type(a) is type(b) is tier4.robot and x==y and
                not self.engine.active,'ROBOT_CONFIGURATION')
        r.helper_sha=x[0];r.track_robot=a;r.track_handle=a.model._address;r.track_data=a.data._address
        r.first_velocity=b
        if r.oracle:require(x==robot_bytes(r.mirror_robot),'ORACLE_MODEL')

    def counted_steps(self):
        return self.w.steps-sum(x['native_steps'] for x in self.w.applied_commands if x.get('external_owner'))

    def offer(self,w,c,source):
        e=self.e
        require(not self.unconfirmed and e['source_ns']==w.source_ns(source),'NOT_KNOWN')
        req=w.runtime.get('plan_to_activate')
        if req and self.pace and e['deadline']-req.sensor_capture_ns>=100000000:self.reject('PLAN_AGE_EXPIRED')
        offer(self,w,c,e,e['deadline'] if self.pace else 0)

    def prepare_veto(self):
        def consume(boundary,w,prev):
            e=self.e
            require(self.pending_event and e['parent_end']<=e['physical_read_ns'] and
              self.pending_event['s']==w.steps==e['s']+20 and boundary is w.veto
              and prev is w.runtime['last_command'] and w.active_receipt_index==e['old'],'NO_OBSERVATION')
            return boundary.last
        self.read_veto=consume

    def sample_parent(self,w,old):
        require(not self.engine.active and self.pending_event is None and self.w is w and
                self.p is w.plant and w.active_receipt_index==self.e['old'] and
                old['native_steps']==20 and (not w.active_receipt_index or
                old['effect_step']+20==w.steps),'SAMPLE_PREDECESSOR')
        parent=self.e;d=w.runtime;p=w.plant;est=d['observer'];a=est.update;original=p.observe
        z0=d['monitor'].latest
        def remember(m,model,**kw):
            o,it=a(m,model,**kw)
            self.measured=m,model,o,it
            return o,it
        def read():
            value=present(p,'human')
            if self.crosscheck:
                same_projection(value,original());self.extra_reads+=1
            return value
        self.before_sample(w)
        try:
            parent['physical_read_ns']=now()
            p.observe=read;est.update=remember
            truth,m=capture_original(w)
            self.after_sample(w)
            self.pending_event=self.e
        finally:
            p.observe=original;est.update=a;self.e=parent
        M,g,o,it=self.measured
        z=d['monitor'].latest
        require(m is M and m is d['measurement_layer'].current and g is d['model'] and
            m.new_sample and o.sample_timestamp_s==m.sample_time_s==z.sample_timestamp_s==
            p.data.time==old['end_physics_s'] and self.pending_event['source_ns']>=parent['parent_end'] and
            np.array_equal(z.robot_joint_torque_command_nm,p.data.ctrl[p.actuator_ids]),'PREFIX_MEASUREMENT')
        if self.crosscheck:true_delta(z,d['last_command'],z0)
        self.nsingle+=1
        parent.update(sampled_parent=w.active_receipt_index,sampled_ns=self.pending_event['source_ns'],
                      sample_end=now(),veto_ns=now())
        w.veto=Box(last=(replace(o,human_model_version='belief_'+str(d.get('model_sequence','prior'))),it,m,z),
                   monitor=d['monitor'])

    def after(self,w):
        e=self.e
        require(w.active and self.pending_event and self.pending_event['s']==w.steps and
                w.active_receipt_index==e['old']+1==e['active'] and
                e['sampled_ns']<=e['permitted_ns']<=e['installed_ns']<=e['ack_ns'] and
                (not self.strict or w.applied_commands[-1]['apply_ns']<=e['deadline']),'PREFIX_EDGE')
        for name in ('last_joint_torque','last_unclipped_joint_torque','last_force','last_moment'):
            setattr(self.view,name,getattr(self.p,name))
        e.update(end=now(),cpu_end=cpu())
        # Keep the ns of actual publication. This updated id identifies the
        # in-flight command, never the parent that generated the measurement.
        self.e=self.pending_event
        self.e.update(sampled_from=e['old'],old=w.active_receipt_index,after_commit_ns=now())
        self.pending_event=None

    def success_edge(self,d,m,o,it):
        require(d is self.w.runtime and d['model_sequence']==351 and
                  o.human_model_version=='belief_351' and self.e['s']==self.w.steps,'UNCONFIRMED_EDGE')
        self.passed=m,d['model'],o,it,self.w.steps,self.w.active_receipt_index

    def reuse_final(self,d,m,g):
        mm,gg,o,it,n,idx=self.passed
        require(d is self.w.runtime and m is mm is d['measurement_layer'].current and
          g is gg is d['model'] and d['model_sequence']==351 and d['observer']._last is it and
          n==self.w.steps and idx==self.w.active_receipt_index and m.sample_time_s==o.sample_timestamp_s==self.p.data.time,
          'FRESH_HANDOFF')
        if self.crosscheck:
            a,h=d['observer'].update(m,g,human_model_version='belief_351')
            require(h is it and np.array_equal(a.as_array(),o.as_array()),'HANDOFF_DIFFERENCE')
        self.repeat_estimates+=1
        return o,it

    def before_handoff(self,x):
        if not x['model_activated']:return
        e=self.e
        require(e['s']==self.w.steps,'BOUNDARY_STEP')
        e['terminal_pending']=True
        self.tspec=x['spec'];self.conf=x['config'];self.clear=x['clearance']
        self.dwell=x['settle_since_s']

    def entry_interlock(self,w,c,prev):
        # Keep all original current Guard predicates, never treat a numeric
        # preview as TRACK or terminate a task clock here.
        e=self.e
        require(e['stage']=='ACTIVE_RECOVERY' and prev is w.runtime['last_command'] and
             self.buffer[0] is c and w.applied_commands[w.active_receipt_index]['native_steps']==20 and
             w.steps==e['s']+self.m and not self.engine.active,'HANDOFF_NO_PARENT')
        if self.pace:until(e['deadline'])
        d=w.runtime
        g=P.ScientificGuard.__new__(P.ScientificGuard)
        g.wall=w;g.plant=self.p;g.spec=self.tspec;g.env=self.clear.envelope;g.config=self.conf
        g.rom=np.array(g.spec.q_bounds_rad).copy()
        g.rom[:,0]=np.maximum(g.rom[:,0],d['model'].q_min_rad)
        g.rom[:,1]=np.minimum(g.rom[:,1],d['model'].q_max_rad)
        g.runtime=dict(d,monitor=w.veto.monitor)
        g.tx=Box(revoked=bool(d.get('stage1g_owner_revoked')))
        g.failure=None;g.fast=[]
        def checked(obj):
            require(obj is c and not g.tx.revoked,'EDGE_DENIED')
        g.writer=checked
        row=dict(source=e['s'],effect=w.steps,parent=w.active_receipt_index,
                 raw_ns=e['available_ns'],parent_end=e['parent_end'],read_ns=now(),
                 at_s=self.p.data.time,previous_dwell_start=self.dwell)
        self.edge_checks.append(row)
        try:
            self.read_veto(w.veto,w,prev)
            t=w.veto.last
            e['veto_ns']=now()
            o,it,m,z=t
            g.current=o,it,m
            require(z.fast_motion_valid and z.human_motion_valid and not d['authority'].evaluate(z).violation,
                    'EDGE_AUTHORITY')
            row.update(fast=z.fast_motion_acceleration_rad_s2,slow=z.human_motion_acceleration_rad_s2,
                     sensor_s=o.sample_timestamp_s,available_ns=e['veto_ns'])
            g.write(c)
            row.update(decision='ELIGIBLE',allowed_ns=now())
        except BaseException as exc:
            row.update(decision=g.failure or str(exc),denied_ns=now())
            self.buffer=None;self.pending_refused=True
            d['stage1g_owner_revoked']=row['decision']
            if g.failure and hasattr(self,'park'):
                self.park(row)
            w.active=False
            if g.failure:raise Miss(g.failure) from exc
            raise
        finally:
            if g.fast:
                # Local Guard callback proves only the numerical checks passed.
                # Only the separately recorded ACK and native ID count as actuation.
                metrics=dict(g.fast[-1]);metrics.pop('written',None)
                row['check']=metrics

    def activate(self,**kw):
        require('certificate_geometry_at_request' not in kw,'PROOF_CONTEXT')
        require(self.current_proof==key(kw['clearance']),'GEOMETRY_CHANGE')
        # Validation's optional geometry input is already present in the original
        # API. Reuse only when the worker returned the exact unaltered schedule.
        s=kw['schedule']
        require(self.atom and self.atom[0]==source_key(kw['belief'],s.candidate,s,S()),'PROOF_CHANGED')
        v=self._cold_activate(certificate_geometry_at_request=self.current_proof,**kw)
        g=v['original_geometry_certificate_reused']
        self.reuses[-1].update(geometry_reused=g,lower=v['current_geometry_continuous_lower_m'])
        if self.check:
            o=V(**kw)
            for k in ('feasible','reference_continuity','current_geometry_continuous_lower_m','current_model_mechanics'):
                require(rt._jsonable(v[k])==rt._jsonable(o[k]),'PROOF_DIFFERENCE_'+k)
            self.reuses[-1]['recomputed_same']=True
        return v

    def _cold_activate(self,**kw):
        s=kw['schedule'];b=kw['belief'];c=s.candidate
        a=self.atom
        if a is None or a[0]!=source_key(b,c,s,S()):
            return V(**kw)
        class Certificate:
            def evaluate(_,other,cand,sched):
                require(other is b and cand is c and sched is s,'RECOVERY_STATIC')
                return pickle.loads(a[1])
        # Execute the original complete activation check. Only its one, pure
        # mechanics screen may be replaced under full equality. Ordinary dynamic
        # checks and geometric certification remain unchanged.
        if getattr(s,'safe_escape',None) is not None:return V(**kw)
        fn=types.FunctionType(V.__code__,dict(A,AdaptiveMechanicsScreenV22=Certificate))
        fn.__kwdefaults__=V.__kwdefaults__
        value=fn(**kw)
        if self.check:
            reference=V(**kw)
            require(rt._jsonable(value)==rt._jsonable(reference),'MECHANICS_ORACLE')
        self.reuses.append(dict(label=c.label,compared=self.check,valid=value['feasible'],digest=a[0][3].hex()))
        return value

    def prepare(self,w,c,source):
        e=self.e;i=e['s'];prev=e['old']
        e.update(ready_ns=now(),ready_cpu=cpu(),stage=w.phase_records[-1]['phase'])
        if self.engine.active:
            require(w.steps==i and w.active_receipt_index==prev and self.view.data.time==source,'PREFIX_UNALIGNED')
            if hasattr(self,"offer"):self.offer(w,c,source)
            self._join_parent()
            tail=getattr(self,'sync_before',0)
            if tail:
                e['inline_from']=w.steps
                e['inline_at']=now()
                self.integrate(tail)
        else:
            require(w.steps==i and self.p.data.time==source and prev==w.active_receipt_index,'PREFIX_UNALIGNED')
            self.integrate(self.m-self.reserve_steps)
        outstanding=self.reserve_steps
        if e.get('offered_ns') and getattr(self,'native_tail',False):
            outstanding-=self.resources.tx.applied_tail
        require(0<=outstanding<=self.reserve_steps and not self.unconfirmed and not self.engine.active and self.buffer is None and
            w.active and w.steps==i+self.m-outstanding and w.active_receipt_index==prev and not w.limit_violations,'PREFIX_BUSY')
        verify=verify_active if outstanding else completed_predecessor
        old=verify(w)
        require(old['native_steps']==((self.m if not prev else 20)-outstanding) and e['source_ns']==w.source_ns(source),'ARM_PARENT')
        d=w.runtime;req=d.get('plan_to_activate');D=e['deadline']
        if req:
            e.update(plan_source=req.sensor_capture_ns,plan=req.request_id)
            if self.pace and D-req.sensor_capture_ns>=100000000:self.reject('PLAN_AGE_EXPIRED')
        self.stage(c,e,i,D,w)
        A=e['available_ns']
        require(type(A) is int and e['writer_ns']<=A<=e['restore_ns'],'RAW_C1B_CLOCK')
        require(verify(w) is old,'PREFIX_RESTORE')
        if outstanding:self.integrate(outstanding)
        e.update(parent_end=int(self.clock[w.steps-1,2]),arrived_ns=now())
        require(old['native_steps']==(self.m if not prev else 20) and w.steps==i+self.m,'PREFIX_COVERAGE')
        if hasattr(self,'sample_parent'):self.sample_parent(w,old)
        interlock=getattr(self,'entry_interlock',None)
        if interlock and e.get('terminal_pending'):
            interlock(w,c,w.runtime['last_command'])
            require(not self.unconfirmed and w.active and not w.limit_violations and self.buffer and
                  w.active_receipt_index==prev and not d.get('stage1g_owner_revoked') and
                  signature(c)==self.buffer[1],'AFTER_INTERLOCK')
        r=native_prepare(w,c,source_sample_time_s=source)
        r.update(effect_step=w.steps,source_step=i,parent=prev,stage_begin=e['writer_ns'],staged_at_ns=A)
        e.update(prepared_ns=now())
        if self.strict:
            r['prepared_at_ns']=r.pop('effective_activation_ns')
            r.update(effective_activation_ns=D,apply_ns=A,actual_command_available_ns=A,
              conservative_activation_ns=D,availability_target_step=w.steps,quantization_delay_ns=e['quantization_ns'],
              host_write_minus_effective_grid_ns=A-D,clock_version='C1b_CAUSAL_CEIL_GRID_WRITE_ONCE')
        return r

    def begin(self,d,count):
        # m-1 irrevocable steps in the owner lane, the last one on the caller
        # after joining. This removes the inter-thread wake-up from the final 250 us.
        return self._parallelfront_begin(d,count-self.reserve_steps)

    def _parallelfront_begin(self,d,count):
        w=self.w;p=self.p;r=verify_active(w);i=w.steps
        end=(i+count)*.00025;ph=w.phase_records[-1]
        require(end<=47.420+1e-10 and end<=ph['start_physics_s']+ph['limit_s']+1e-10 and w.active and
               not w.stop_check and not w.limit_violations and not getattr(w,'owner_revoked',False),'PREFIX_PHASE')
        require(w.runtime is d and self.e['s']==i and i%20==0 and r['native_steps']+count<=20 and r['applied'] and
            r.get('effect_step',0)+r['native_steps']==i,'PREFIX_OWNER')
        v=self.view;v.data=Box(time=p.data.time)
        for field in ('last_joint_torque','last_unclipped_joint_torque','last_force','last_moment'):
            setattr(v,field,getattr(p,field))
        self.h=d['contract'].reference_motion_history
        self.hclock=self.h.clock;self.h.clock=lambda:v.data.time
        d['plant']=w.plant=v
        self.e['dispatch_ns']=now();self.issued+=1
        self.engine.begin(w.active_receipt_index,r['command_torque_nm'],count,20-r['native_steps'],i,self.deadline(i) if self.pace else 0)

    def finish(self):
        self._join_parent()
        self.e['before_last_ns']=now()
        self.integrate(1)

    def _join_parent(self):
        w=self.w;p=self.p;u=self.engine;r=w.applied_commands[w.active_receipt_index]
        try:t=u.join()
        finally:
            w.steps+=u.block.done;r['native_steps']+=u.block.done;r['end_physics_s']=p.data.time
            w.plant=w.runtime['plant']=p;self.h.clock=self.hclock;self.view.data=p.data
        require(t[-1,0]==p.data.time and u.idx+len(t)==w.steps,'PREFIX_STEP')
        p._interface_value=span.interface(t[-1]);p._native_tuple=None
        self.e['returned_ns']=now();self.joined+=1

    def integrate(self,count):
        # This is a strictly synchronous span. No other operation on mjData
        # can be enqueued until the C call has finished.
        eng=self.engine;worker=eng.lane
        require(not eng.active,'CONCURRENT_USE')
        eng.lane=None
        try:self._prefix_integrate(count)
        finally:eng.lane=worker

    def _prefix_integrate(self,count):
        w=self.w;u=self.engine;p=self.p;r=verify_active(w);i=w.steps
        end=(i+count)*.00025
        ph=w.phase_records[-1]
        require(end<=47.420+1e-10 and end<=ph['start_physics_s']+ph['limit_s']+1e-10 and w.active and
               not w.stop_check and not w.limit_violations and not getattr(w,'owner_revoked',False),'PREFIX_PHASE')
        require(r['native_steps']+count<=20 and r['applied'] and
            r.get('effect_step',0)+r['native_steps']==i,'PREFIX_OWNER')
        u.begin(w.active_receipt_index,r['command_torque_nm'],count,20-r['native_steps'],i,self.deadline(i) if self.pace else 0)
        try:t=u.join()
        finally:
            w.steps+=u.block.done;r['native_steps']+=u.block.done;r['end_physics_s']=p.data.time
        require(t[-1,0]==p.data.time and w.steps==i+count,'PREFIX_STEP')
        p._interface_value=span.interface(t[-1]);p._native_tuple=None
        # Store evidence at each step inside the native routine and aggregate
        # these exact values when the session ends. There were no contacts:
        # the native guard rejects on the first contact or ROM departure.
        if w.steps%20==0 and self.m!=20:w.capture()

    def __init__(self,m,mode,lib,init=None):
        self.m=m;self.lib=lib;self.mode=mode
        self.pace=mode!='science';self.strict=mode=='enforce'
        self.clock=np.empty((70000,3),np.int64);self.rec=np.empty((70000,65))
        self.events=[];self.failed=None;self.entered=False
        self.offset=None;self.init=init;self.loaded=False
        self.live=False;self.global_source=True;self.has_stage=False
        self.no_after=False
        self.direct=direct_apply(m)

    def deadline(self,step):
        return self.E+step*H

    def reject(self,name):
        t=now()
        if self.failed is None:self.failed=dict(failure=name,n=self.w.steps,at=t)
        self.e.update(error=name,at_ns=t)
        if self.strict:raise Miss(name)

    def before_sample(self,w):
        require(not self.engine.active and w.steps%20==0,'PREFIX_SAMPLE')
        if not w.steps:
            self.E=w.epoch_ns
            require(not self.events and w.applied_commands[0]['origin']=='offline validated support continuing into active epoch'
                  and w.applied_commands[0]['applied'] and not w.active_receipt_index,'STARTUP_SUPPORT')
            worker.index_fresh(w)
        if self.pace:until(self.deadline(w.steps))
        self.e=dict(s=w.steps,stage=w.phase_records[-1]['phase'],nominal=self.deadline(w.steps),
                 old=w.active_receipt_index,deadline=self.deadline(w.steps+self.m),start=now(),cpu=cpu())
        self.events.append(self.e)

    def after_sample(self,w):
        e=self.e
        e.update(source_ns=w.samples[-1]['source_capture_ns'],after_ns=now())
        require(w.samples[-1]['sample_time_s']==w.plant.data.time and
                (not self.pace or e['source_ns']>=e['nominal']),'FUTURE_SOURCE')

    def collect(self):
        if self.loaded or not hasattr(self,'E'):return
        self.loaded=True;w=self.w;n=self.length;p=self.p
        x=self.rec[:n]
        rows=[];h=[];guard=w.runtime.get('true_physics_monitor')
        require(n==0 or self.engine.block.result==0,'PREFIX_FAILED_INTEGRATION')
        q=np.empty((n,8));dq=np.empty_like(q)
        q[:,p.robot_qpos_indices]=x[:,13:19];q[:,p.human_qpos_indices]=x[:,25:27]
        dq[:,p.robot_dof_indices]=x[:,19:25];dq[:,p.human_dof_indices]=x[:,27:29]
        for j,r in enumerate(x):
            rows.append(dict(time_s=r[0],host_step_start_ns=int(self.clock[j,1]),host_step_finish_ns=int(self.clock[j,2]),
                        qpos_evaluation_only=q[j],qvel_evaluation_only=dq[j],command_torque_nm=r[7:13],command_id=int(r[1]),contact_pairs_evaluation_only=()))
            h.append(dict(time_s=r[0],translation_m=r[37:40].copy(),rotation_rad=r[43:46].copy()))
        w.native_states[:0]=rows
        # Preserve any history accumulated by the startup support outside the epoch.
        # p.observe() recorded samples at s and at e during prefix control.
        # Native rows were collected in a separate order-preserving buffer.
        # Match *all* shared time points bytewise before coalescing duplicates.
        # Do not prepend dense rows to a sparse copy of that same time span.
        z=p.interface_history
        top=self.hcount
        end=float(x[-1,0]) if n else 0.
        while top<len(z) and z[top]['time_s']<=end:top+=1
        observed=z[self.hcount:top]
        ts=np.array([a['time_s'] for a in observed])
        ids=np.searchsorted(x[:,0],ts)
        require(len(observed)==0 or (ids[-1]<n and np.array_equal(x[ids,0],ts)
                 and np.all(np.diff(ids)>0)),'INTERFACE_TIME')
        if len(observed):
            delta=np.array([a['translation_m'] for a in observed])
            rot=np.array([a['rotation_rad'] for a in observed])
            np.savez_compressed(out/'front_refresh.npz',idx=ids,stamp=ts,delta=delta,rotation=rot,
                native_xyz=x[ids,37:40],native_rot=x[ids,43:46])
            require(np.array_equal(delta,x[ids,37:40]) and np.array_equal(rot,x[ids,43:46]),'INTERFACE_FIELDS')
        z[self.hcount:top]=h
        history_time=np.array([a['time_s'] for a in z])
        count=getattr(w,'archive_count',0)
        if count:
            from segments import segments
            ht=np.empty(self.hcount+w.steps)
            ht[:len(z)]=history_time
            i=len(z)
            for block in segments(out/'segments'):
                x1=block['x']
                ht[i:i+len(x1)]=x1[:,0]
                i+=len(x1)
            require(i==len(ht),'INTERFACE_COUNT')
            history_time=ht
        require(np.all(np.diff(history_time)>0) and len(z)+count==self.hcount+w.steps and
               history_time[-1]==p.data.time,'ORDERED_INTERFACE')
        np.save(out/'history_time.npy',history_time)
        store('prefix_samples.json',dict(sparse=len(observed),new_native=n,
             initial=self.hcount,world=w.steps,result=len(z)+count,equal=True))
        for i,ph in enumerate(w.phase_records):
            stage=ph['phase']
            if stage=='TASK':break
            l=int(round(ph['start_physics_s']/.00025))
            y=x[l:min(n,int(round(ph.get('end_physics_s',n*.00025)/.00025)))]
            if not len(y):continue
            guard.minimum_clearance_m[stage]=min(guard.minimum_clearance_m[stage],float(min(y[:,3])))
            guard.step_count[stage]+=len(y);guard.interface_load_observation_count[stage]+=len(y)
            for key,a in [('maximum_interface_force_n',31),('maximum_interface_moment_nm',34)]:
                g=getattr(guard,key);g[stage]=max(g[stage],float(np.max(np.linalg.norm(y[:,a:a+3],axis=1))))
        if guard is not None:store('front_monitor.json',guard.record())
        else:require(n==0,'MISSING_PHYSICAL_MONITOR')


    def run(self,callback):
        owner=self.resources.owner
        try:
            with self.install():start(self,callback)
        except BaseException as error:
            owner.stop(error)
            raise
        finally:
            owner.end_session()
            owner.cleanup(self.save)
