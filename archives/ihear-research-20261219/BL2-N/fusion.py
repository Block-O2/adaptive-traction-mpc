"""B16 simulation-only post-feedback blend. No plant writes and no change to the official reference."""
import dataclasses
from time import perf_counter_ns as ns
from study import PH,sha
from common import rt
from infer_n import Policy,observation
import numpy as np
from traction_mpc_stage4 import cuff_allocator as ca,safety_filter as sf
from traction_mpc_stage5.full3d_adaptive_integration_v1.rigid_table_reference import RigidTableReferenceEnvelopeV1

def protected(events):
    for e in reversed(events):
        if e['event']=='RESUME_ACTIVATED':return False
        if e['event'] in ('FALLBACK_COMMITTED','FALLBACK_STOPPED','FALLBACK_HOLD','PRIMARY_REJECTED_ESCAPE_RETAINED'):return True
    return False

def impedance_delta(model,x,a,kp,d):
    # Two pure inverse dynamics evaluations. No transfer, integrator, estimator or transaction re-entry.
    return model.inverse_dynamics(x[:2],x[2:],a+kp*d)-model.inverse_dynamics(x[:2],x[2:],a)

class Feedback:
    def __init__(self,j):
        self.j=j
        self.arm=j['arm']
        self.fraction=j.get('fraction',.125)
        self.pi=None
        if 'weights' in j:
            assert sha(j['weights'])==j['hash']
            self.pi=Policy(j['weights'],j.get('seed',0))
        self.rows=[]
        self.dec=[]
        self.active=None
        self.last=np.zeros(2)
        self.prev_w=None
        self.phase=None
        self.trigger=None
        self.fault=''
        self.expected=None

    def install(self):
        original=rt._execute_interval
        def interval(runtime,**kw):
            if kw['candidate'].execution_context is not rt.WaypointExecutionContext.TASK:
                return original(runtime,**kw)
            assert runtime['wall_session'].scientific and kw['actuation_enabled']
            self.active=runtime
            self.expected=None
            self.timing={k:0. for k in ('allocator','filter','actor','blend','write','nominal','supervisor')}
            start=ns()
            try:
                command,info=original(runtime,**kw)
                row=self.rows[-1]
                attempt=runtime['last_execution_attempt']
                row.update(actual=command.joint_torque_command_nm,actual_general=attempt['generalized_action_nm'],
                    mode=info['safety_mode'],steps=attempt['native_steps'],
                    postbox=attempt['incremental_acceleration_projection']['post_filter_box_satisfied'],
                    postgap=attempt['clearance_feedback']['post_filter_gap_constraint_satisfied'],
                    **self.timing,interval=(ns()-start)/1e3)
                if row['mode']!='TRACK':
                    row['executed']=np.zeros(2)
                    row['gate']='takeover'
                self.last=row['executed']
                return command,info
            finally:self.active=None
        rt._execute_interval=interval
        original_command=rt.HumanWaypointMPCShadowContractV1.command
        def command(contract,**kw):
            ts=ns()
            b=original_command(contract,**kw)
            if self.active is None:return b
            self.timing['nominal']=(ns()-ts)/1e3
            return self.route(contract,kw,b)
        rt.HumanWaypointMPCShadowContractV1.command=command
        native=rt.Stage5LoadedTrackBrakeSupervisor.command
        def supervisor(obj,**kw):
            t=ns()
            d=native(obj,**kw)
            if self.active is not None:
                self.timing['supervisor']=(ns()-t)/1e3
                if d.mode=='TRACK' and self.expected is not None:
                    assert d.executable_preview is self.expected and d.safety_filter['status']==rt.SAFE_UNCHANGED
            return d
        rt.Stage5LoadedTrackBrakeSupervisor.command=supervisor
        def measure(cls,name,key):
            fn=getattr(cls,name)
            def timed(*args,**kw):
                t=ns()
                try:return fn(*args,**kw)
                finally:
                    if self.active is not None:self.timing[key]+=(ns()-t)/1e3
            setattr(cls,name,timed)
        measure(ca.CuffAwareSagittalAllocator,'allocate_wrenches_batch','allocator')
        measure(sf.Stage4ExecutableForceFilter,'__call__','filter')
        measure(rt.ScientificPhysicsSession,'apply','write')

    def sample(self,obs,p,elapsed,u):
        i=len(self.dec)
        mu=z=raw=np.zeros(2)
        lp=0.
        self.fault=''
        t=ns()
        if self.pi:
            try:mu,z,raw,lp=self.pi.sample(obs,self.j.get('stochastic',False))
            except (ValueError,FloatingPointError,ArithmeticError):
                self.fault='actor_exception'
        self.timing['actor']=(ns()-t)/1e3 if self.pi else 0.
        if self.arm=='pulse':
            section=self.j['section']
            if self.trigger is None and ((section=='end' and p=='RETURN' and abs(obs[:2]-obs[41:43]).max()<np.deg2rad(5))
                or (section==p and elapsed>=(.25 if p=='HOLD' else 1.5))):self.trigger=i
            if self.trigger is not None and i-self.trigger<12:raw=np.array([1.,-.6])*self.j['sign']
        if self.arm=='sine':raw=np.sin([i*.031,i*.049])
        if self.arm=='fault':
            if i==50:raw=np.array([np.nan,0])
            if i==75:raw=np.array([5.,-20.])
            if i==110:
                try:raise FloatingPointError('injected network failure')
                except FloatingPointError:self.fault='actor_exception'
        if not np.isfinite(np.r_[mu,z,raw,lp]).all() or np.max(abs(raw))>1:self.fault='invalid'
        if self.arm=='zero':raw=np.zeros(2)
        decoded=np.zeros(2) if self.fault else raw*u
        self.request=self.last+(1-np.exp(-.010/.080))*(decoded-self.last) if not self.fault else np.zeros(2)
        self.dec.append(dict(observation=obs,latent=z,sampled_action=raw,mu=mu,logp=lp,decoded=decoded,
                             request=self.request,first=len(self.rows),fault=self.fault))

    def route(self,contract,kw,b):
        start=ns()
        run=self.active
        m=kw['measurement']
        o=kw['observation']
        x=o.as_array()
        it=kw['interface_state']
        model=contract.human_model
        mapped=b.mapped_waypoint
        c=mapped.candidate
        spec=contract.spec
        p=c.phase.value
        t=o.sample_timestamp_s
        if self.phase is None:self.origin=t
        if self.phase!=p:self.phase=p;self.pt=t
        w=np.concatenate([it.measured_force_world_n,it.measured_moment_world_nm])
        ref=np.concatenate([c.q_waypoint_rad,c.dq_waypoint_rad_s])
        attempt=run['last_execution_attempt']
        inc=attempt['incremental_acceleration_projection']
        safe=attempt['clearance_feedback']
        u=self.fraction*np.array(spec.task_joint_acceleration_limit_rad_s2)/contract.position_gain
        valid=bool(m.new_sample and abs(m.sample_time_s-t)<1e-10 and 0<=m.age_s<.005
                   and b.motion_envelope_history_valid and np.min(b.acceleration_margin_rad_s2)>=-1e-12)
        if len(self.rows)%2==0:
            obs=observation(x,m.robot_q_rad,m.robot_dq_rad_s,w,w if self.prev_w is None else self.prev_w,
                ref,b.generalized_action_nm,np.eye(3)[PH.index(p)],c.phase_goal_rad,[30-(t-self.origin),10-(t-self.pt)],
                model.beta,run['last_command'].joint_torque_command_nm,self.last,m.age_s,valid)
            self.prev_w=w
            if not np.isfinite(obs).all():raise ValueError('nonfinite causal input')
            self.sample(obs,p,t-self.pt,u)
        f=b.filter_result
        nominal=f.filtered_preview.command if f.feasible else None
        b6=nominal.joint_torque_command_nm if nominal is not None else np.full(6,np.nan)
        row=dict(time=t,phase=p,ref=ref,estimate=x,wrench=w,nominal_tau=b.generalized_action_nm,
                 b6=b6,delta=np.zeros(2),fused=b.generalized_action_nm,executed=np.zeros(2),gate='zero',
                 projected=self.request,proposal=b.generalized_action_nm,filter_status=f.status,
                 proposed6=b6,filter_change=np.zeros(6),raw_acc=b.desired_human_acceleration_rad_s2,
                 predicted=inc['projected_rad_s2'],gap=safe['gap_m'],geometric_margin=np.nan,
                 tracking_margin=np.nan,applied_index=len(self.dec)-1)
        self.rows.append(row)
        def finish(gate,cmd=b):
            row['gate']=gate
            self.timing['blend']=(ns()-start)/1e3-self.timing['actor']
            return cmd
        if self.fault:return finish(self.fault)
        if not valid or protected(run['safe_fallback_events']) or run['supervisor'].mode!='TRACK' or not run.get('last_action_executable_verified',False):
            return finish('protected')
        if f.status!=rt.SAFE_UNCHANGED or not run['supervisor']._command_is_safe(f.filtered_preview):
            return finish('native')
        if not np.any(self.request):return finish('zero')
        d=self.request
        if not np.isfinite(d).all() or np.any(abs(d)>u+1e-10):return finish('range')
        delta=impedance_delta(model,x,b.desired_human_acceleration_rad_s2,contract.position_gain,d)
        tau=b.generalized_action_nm+delta
        row.update(delta=delta,proposal=tau)
        if not np.isfinite(tau).all():return finish('invalid')
        target=rt.with_explicit_robot_target(mapped.execution_target,mapped.reference,
            linear_velocity_world_m_s=None,angular_velocity_world_rad_s=None)
        context=rt.build_stage5_loaded_execution_context(plant=kw['plant'],measurement=m,observation=o,
            interface_state=it,human_model=model,cuff_allocator=contract.cuff_allocator,target=target)
        filt=context.make_force_filter()
        filt(tau[None,:])
        test=filt.selected_result(tau)
        row['filter_status']=test.status
        if not test.feasible:return finish('infeasible')
        cmd=test.filtered_preview.command
        torque=cmd.joint_torque_command_nm
        row.update(proposed6=torque,filter_change=torque-test.nominal_preview.command.joint_torque_command_nm)
        if test.status!=rt.SAFE_UNCHANGED or not run['supervisor']._command_is_safe(test.filtered_preview):
            return finish('filter')
        if not np.all(np.isfinite(np.r_[torque,cmd.wrench_total_world,w])):return finish('invalid')
        if (np.any(abs(torque)>[436,436,194,102,66,66]) or np.max(abs(torque-cmd.unclipped_joint_torque_nm))>1e-10
            or np.linalg.norm(w[:3])>200 or np.linalg.norm(w[3:])>60
            or np.linalg.norm(cmd.force_total_n)>200 or np.linalg.norm(cmd.moment_total_nm)>60
            or np.any(abs(m.robot_dq_rad_s)>rt.CR12_VELOCITY_LIMITS_RAD_S)):return finish('mechanics')
        moment=cmd.moment_total_nm+np.cross(context.robot_from_human_world_m,cmd.force_total_n)
        dtau=model.geometry.generalized_input_from_wrench(x[:2],cmd.force_total_n-inc['baseline_command_force_n'],
            moment-inc['baseline_command_moment_about_current_human_point_nm'])
        a=inc['measured_rad_s2']+np.linalg.solve(inc['response_mass_matrix'],dtau)
        row['predicted']=a
        if not np.isfinite(a).all() or np.any(abs(a)>inc['internal_bound_rad_s2']+1e-8):return finish('acceleration')
        if (safe['gap_m']<0 or safe['model_gap_gradient_m_rad']@a+safe['model_curvature_m_s2']
                <safe['required_gap_acceleration_m_s2']-1e-8):return finish('clearance')
        q=x[:2];v=x[2:]
        v1=v+.005*a
        q1=q+.0025*(v+v1)
        bounds=np.array(spec.q_bounds_rad)
        if (np.any(np.minimum(q,q1)<bounds[:,0]) or np.any(np.maximum(q,q1)>bounds[:,1])
            or np.any(np.maximum(abs(v),abs(v1))>spec.task_joint_velocity_limit_rad_s)):return finish('rom')
        # Registered arrival tolerance used as a conservative extra local tracking reserve.
        margin=np.asarray(spec.joint_angle_completion_tolerance_rad)-np.maximum(abs(q-ref[:2]),abs(q1-ref[:2]-.005*ref[2:]))
        row['tracking_margin']=margin.min()
        if not np.all(margin>=0):return finish('tracking')
        env=RigidTableReferenceEnvelopeV1(model.geometry)
        margins=env.margins(np.stack([q,q1]))
        row['geometric_margin']=np.min(np.stack(list(margins.values())))
        if not row['geometric_margin']>=0:return finish('geometry')
        # Exactly this selected filter preview will be consumed by the native supervisor.
        self.expected=test.filtered_preview
        row.update(executed=d,fused=tau)
        return finish('accepted',dataclasses.replace(b,generalized_action_nm=tau,filter_result=test))

    def save(self,dest):
        for tag,rows in [('fast',self.rows),('action',self.dec)]:
            if not rows:continue
            keys=set().union(*(row.keys() for row in rows))
            cols={}
            for k in sorted(keys):
                sample=next(row[k] for row in rows if k in row)
                missing=np.full(np.shape(sample),np.nan) if not isinstance(sample,str) else ''
                cols[k]=np.asarray([r.get(k,missing) for r in rows])
            np.savez_compressed(dest/(tag+'.npz'),**cols)
