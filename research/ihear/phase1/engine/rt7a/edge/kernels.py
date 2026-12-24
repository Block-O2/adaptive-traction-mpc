"""Frozen callable bodies. Mount with the verified provider's isolated numeric namespace.
These are never executed as source strings. Each isolated binding is made before the epoch.
"""
from __future__ import annotations
from types import FunctionType

def mount(body,namespace,**bindings):
    fn=FunctionType(body.__code__,dict(namespace,**bindings),body.__name__,body.__defaults__)
    fn.__kwdefaults__=body.__kwdefaults__
    return fn

def geometry(path,scheduler,limits,sign,trial=None):
    verify_motion(path, limits, sign)
    q = np.stack([path.sample(t).q_rad for t in NODES])
    # Directed velocity was checked over the entire cubic, so both endpoints
    # bound each coordinate. The same fact fixes the proximal installation branch.
    rom = np.asarray(scheduler.spec.q_bounds_rad)
    if (not np.isfinite(q).all() or np.any(q < np.maximum(limits.rom[:, 0], rom[:, 0]))
            or np.any(q > np.minimum(limits.rom[:, 1], rom[:, 1]))):
        raise Denied('reference outside finite ROM')
    evaluator = scheduler.clearance_evaluator
    bounds = gap_bounds(evaluator.envelope, q, limits.velocity, limits.acceleration, DT)
    if trial is not None:
        trial['current_lower_m'] = bounds
    for name, lower in bounds.items():
        if lower < 0:
            raise Denied(f'{name} lower {lower:.12g} m')
    evidence = shank_state(path.sample(H), evaluator.envelope, limits,
                              np.column_stack((np.maximum(limits.rom[:,0],rom[:,0]),
                                               np.minimum(limits.rom[:,1],rom[:,1]))), sign,
                              path.candidate.phase_goal_rad, scheduler.spec.joint_angle_completion_tolerance_rad)
    if trial is not None:
        trial['end_state_geometry'] = evidence
    if evidence['method'] == 'empty_directed_domain':
        raise Denied('SHANK_STATE_EMPTY_DIRECTED_DOMAIN')
    if evidence['margin_m'] < 0:
        raise Denied('SHANK_STATE_'+evidence['limiting_test'])
    return evaluator,bounds,evidence

def reference(x,phase):
 s=normal_schedule(fork_values(x),(0,0),rt._candidate('BAT_stationary',phase,x.q_rad,np.zeros(2),spec))
 return s

def inspect_candidate(path, scheduler, belief, limits, sign, source, wrench, force_mean, *, trial=None):
    if sign is None or len(path.plan.pieces) != 1 or path.duration_s != H:
        raise Denied('expected directed normal 50 ms reference')
    if (wrench.shape != (5, 6) or not np.isfinite(wrench).all()
            or not np.isfinite([source, force_mean]).all()):
        raise Denied('invalid five-point prediction')
    force = float(np.linalg.norm(wrench[:, :3], axis=1).max())
    moment = float(np.linalg.norm(wrench[:, 3:], axis=1).max())
    if force > 200 or moment > 60:
        raise Denied(f'predicted five-point peak {force:.9g} N / {moment:.9g} Nm')
    evaluator,bounds,evidence=certify(path,scheduler,belief,limits,sign)
    return NormalPacket(path, model_key(belief, evaluator), source), dict(end_state_geometry=evidence,
        model_gap_lower_m=bounds, mean_force_N=float(force_mean),
        sample_peak_force_N=force, sample_peak_moment_Nm=moment)
def stationary(x,f,phase,ph,idx,target,old=None):
 if np.any(jet(x)[1:]) or (old and not rt.in_original_terminal_box(spec,x.q_rad,spec.start_return_target_rad if phase is RET else go)):
  raise ValueError('NOT_REST')
 s=obtain(x,phase)
 vs=components(np.zeros((1,2)),x=x,sign=ph.sign,hard_accel=lim.acceleration,span=abs(go-spec.start_return_target_rad),model=mo,residual=residual(f),arm='C3')
 p,proof=inspect_candidate(s,sch,belief,lim,ph.sign,f.t,vs[-1][0],vs[1][0])
 row=dict(request_id=idx,selected='rest',digest=s.digest,origin_digest=old.row['origin_digest'] if old else s.digest,
          origin_capture_ns=old.row['origin_capture_ns'] if old else f.capture,source_s=f.t,checks=proof)
 return make_plan(target,f.k,old.origin if old else f.k,phase,ph,p,None,row)


def clearance_acceleration_correction(model, state, acceleration, interface, limits,
                                      *, response_s=.04, adverse_acceleration_m_s2=.5,
                                      protect_conservative_shank=False,launch_tick=None):
    q, dq = np.asarray(state[:2]), np.asarray(state[2:])
    a = np.asarray(acceleration, dtype=float)
    env = RigidTableReferenceEnvelopeV1(model.geometry)
    gap = env.measured_sleeve_gap(interface.human_position_world_m, interface.human_rotation_world)
    axis = np.asarray(interface.human_rotation_world)[:, 0]
    az = float(axis[2])
    az_dot = float(np.cross(interface.human_angular_velocity_world_rad_s, axis)[2])
    gap_velocity = (float(interface.human_velocity_world_m_s[2])
                    + (-SLEEVE_HALF_LENGTH_M * np.sign(az)
                       + SLEEVE_OUTER_RADIUS_M * az / np.sqrt(max(1e-12, 1-az*az))) * az_dot)
    # Evaluate the model gradient only; its absolute position is replaced by
    # causal sleeve geometry. The 10 um reserve exceeds the 3.2 um observed
    # reconstruction error in the retained baseline; it is not a new limit.
    eps = 1e-5
    basis = np.eye(2) * eps
    rows = np.empty((7,2))
    rows[:2]=q[None,:]+basis
    rows[2:4]=q[None,:]-basis
    rows[4]=q+eps*dq
    rows[5]=q
    rows[6]=q-eps*dq
    values=env.margins(rows)['sleeve_m']
    grad=(values[:2]-values[2:4])/(2*eps)
    directional=(values[4]-2*values[5]+values[6])/(eps*eps)
    required = 2*(1e-5-gap-response_s*gap_velocity)/(response_s**2) + adverse_acceleration_m_s2
    shortfall = max(0., required - float(grad@a) - float(directional))
    adjusted = a.copy()
    # Project onto a single gap-acceleration half-space within the original
    # joint-acceleration box. Explicit active-set solve, no hidden clipping.
    free = np.ones(2, dtype=bool)
    if shortfall > 0:
        adjusted = np.clip(adjusted, -limits, limits)
        for _ in range(3):
            remaining = required - float(grad@adjusted) - float(directional)
            if remaining <= 1e-10:
                break
            direction = np.where(free, grad, 0.)
            norm = float(direction@direction)
            if norm < 1e-15:
                break
            proposed = adjusted + remaining/norm * direction
            saturated = np.abs(proposed) > limits
            adjusted = np.clip(proposed, -limits, limits)
            free &= ~saturated
        if launch_tick is not None and not protect_conservative_shank:
            from smooth import distribute
            adjusted=distribute(launch_tick,response_s,model.mass_matrix(q),grad,limits,a,adjusted)
    shank_record=None
    if protect_conservative_shank:
        shank_gap=float(env.margins(q)['distal_shank_m'][0])
        shank_grad=(env.margins(q[None,:]+basis)['distal_shank_m']
                    -env.margins(q[None,:]-basis)['distal_shank_m'])/(2*eps)
        shank_curvature=float((env.margins(q+eps*dq)['distal_shank_m'][0]
                    -2*shank_gap+env.margins(q-eps*dq)['distal_shank_m'][0])/(eps*eps))
        shank_velocity=float(shank_grad@dq)
        shank_required=2*(-shank_gap-response_s*shank_velocity)/(response_s**2)+adverse_acceleration_m_s2
        adjusted,joint_feasible=project_acceleration_halfspaces(a,
            np.vstack([grad,shank_grad]),[required-directional,shank_required-shank_curvature],np.asarray(limits))
        shank_record={'source':'current causal model geometry/state with unchanged .46m shank upper bound and1mm margin',
            'gap_m':shank_gap,'gap_velocity_m_s':shank_velocity,'model_gap_gradient_m_rad':shank_grad,
            'model_curvature_m_s2':shank_curvature,'required_gap_acceleration_m_s2':shank_required,
            'joint_halfspace_box_feasible':joint_feasible,
            'constraint_satisfied':bool(shank_grad@adjusted+shank_curvature>=shank_required-1e-8)}
    correction = difference(model,q,dq,adjusted,a)
    record = {'gap_m':gap, 'gap_velocity_m_s':gap_velocity,
              'model_gap_gradient_m_rad':grad.copy(), 'model_curvature_m_s2':float(directional),
              'joint_acceleration_box_rad_s2':np.asarray(limits).copy(),
              'response_s':response_s,'adverse_acceleration_m_s2':adverse_acceleration_m_s2,
              'required_gap_acceleration_m_s2':required,'requested_acceleration_rad_s2':a,
              'adjusted_acceleration_rad_s2':adjusted,'correction_nm':correction,
              'active':shortfall>0,'constraint_satisfied':float(grad@adjusted)+directional>=required-1e-8}
    if shank_record is not None:
        record['conservative_shank']=shank_record
        record['active']=bool(np.any(np.abs(adjusted-a)>1e-12))
    return correction, record


def write(self, command):
    with meter('fast_prewrite'):
        if self.tx.revoked:
            self.fail('TRACK_REVOKED')
        prior = self.wall.applied_commands[self.wall.active_receipt_index]
        now = float(self.plant.data.time)
        obs, interface, measurement = self.current
        split = self.runtime['monitor'].latest
        if (not prior['applied'] or prior['native_steps'] != 20 or prior['end_physics_s'] != now
                or measurement.sample_time_s != now or obs.sample_timestamp_s != now
                or split.sample_timestamp_s != now or not split.fast_motion_valid
                or not np.array_equal(prior['command_torque_nm'], self.plant.last_joint_torque)):
            self.fail('STALE_ESTIMATE_OR_PREDECESSOR')
        z = obs.as_array();q,v=z[:2],z[2:]
        measured = np.concatenate((interface.measured_force_world_n,interface.measured_moment_world_nm))
        # Rebase both final executable commands to the same current human point,
        # using the robot attachment position measured at each command's source.
        point = interface.human_position_world_m
        force = command.force_total_n
        old_force = np.array(prior['selected_command_force_total_n'])
        old_moment = prior['selected_command_moment_total_nm'] + np.cross(
            prior['command_source_robot_point_m'] - point, old_force)
        moment = command.moment_total_nm + np.cross(measurement.attachment_position_m-point, force)
        delta = np.concatenate((force-old_force,moment-old_moment))
        model = self.runtime['model']
        tau = model.geometry.generalized_input_from_wrench(q, delta[:3], delta[3:])
        a = split.fast_motion_acceleration_rad_s2 + np.linalg.solve(model.mass_matrix(q), tau)
        dt = self.wall.sensor_steps*self.wall.dt
        end_v,qs=self.rapid.poses(q,v,a,dt)
        end_q=qs[-1]
        gaps = {k: float(z.min()) for k,z in self.env.margins(qs).items()}
        predicted = measured+delta
        torque = command.joint_torque_command_nm
        row = dict(time=now, predecessor=prior['receipt_index'], q=q, v=v, predicted_a=a,
                   predicted_q=end_q, predicted_v=end_v, measured_wrench=measured,
                   predicted_wrench=predicted, min_sampled_gap_m=gaps, torque=torque.copy())
        self.fast.append(row)
        if self.rapid.oracle:self.rapid.oracle_row(self,command,row)
        if not self.rapid.interior(self,measured,predicted,gaps,torque,command.unclipped_joint_torque_nm):
            if not np.isfinite(np.concatenate((qs.ravel(),end_v,a,measured,predicted,torque,tuple(gaps.values())))).all(): self.fail('NONFINITE_FAST')
            if not np.allclose(torque,command.unclipped_joint_torque_nm,rtol=0,atol=1e-10):
                self.fail('SATURATED_COMMAND_RESPONSE_UNAVAILABLE')
            if min(gaps.values()) < 0: self.fail('FAST_CALIBRATED_CLEARANCE')
            if np.any(qs < self.rom[:,0]) or np.any(qs > self.rom[:,1]): self.fail('FAST_ROM')
            if np.any(abs(end_v)>self.spec.task_joint_velocity_limit_rad_s): self.fail('FAST_VELOCITY')
            if np.any(abs(a)>self.spec.task_joint_acceleration_limit_rad_s2): self.fail('FAST_ACCELERATION')
            for w in (measured,predicted):
                if np.linalg.norm(w[:3])>self.config['cuff_force_limit_n']: self.fail('FAST_FORCE')
                if np.linalg.norm(w[3:])>self.config['cuff_moment_limit_nm']: self.fail('FAST_MOMENT')
    self.writer(command)
    row['written'] = True


def original_constants(self):
 g=self.geometry;e=r.STAGE5_GEOMETRY.end_effector_from_cuff;t=np.asarray(e.translation,dtype=float)
 px=float(g.plane_x_world[2]);pz=float(g.plane_z_world[2]);hip=(float(g.origin_world_m[2])+g.hip_plane_m[0]*px)+g.hip_plane_m[1]*pz
 norm=float(np.linalg.norm(t));length=max(0.,norm-r.SLEEVE_OUTER_RADIUS_M)
 offset=np.asarray(e.rotation).T@t
 frame_y=float(np.cross(g.plane_z_world,g.plane_x_world)[2])
 params=np.asarray([px,pz,hip,g.thigh_length_m,self.shank_length_upper_m,g.cuff_distance_m,self.cuff_reference_translation_world_m[2],r.SLEEVE_HALF_LENGTH_M,.5*r.STAGE5_GEOMETRY.cuff_bar_length_m,self.registered_proximal_installation_gap_lower_m,r.THIGH_RADIUS_M,r.BED_HEIGHT_M,r.SHANK_RADIUS_M,self.existing_shank_margin_m,r.SLEEVE_OUTER_RADIUS_M,r.STAGE5_GEOMETRY.cuff_bar_radius_m,length,offset[0],frame_y*offset[1],offset[2],norm,math.pi],dtype=float)
 return params
def evaluate(rows,params):
 phi=rows[:,0]-rows[:,1];trigs=np.asarray([np.cos(rows[:,0]),np.sin(rows[:,0]),np.cos(phi),np.sin(phi)])
 out=n.table_margins(rows,trigs,params)
 return {name:out[i] for i,name in enumerate(('proximal_thigh_m','distal_shank_m','sleeve_m','cuff_bar_m','cuff_adapter_m'))}


def build_stage5_loaded_execution_context(
    *,
    plant: Any,
    measurement: Any,
    observation: ControllerTaskObservation,
    interface_state: EstimatedInterfaceState,
    human_model: Any,
    cuff_allocator: Any,
    target: Stage5LoadedExecutionTarget,
) -> Stage5LoadedExecutionContext:
    """Bind the one explicit Stage-5 target used by screening and execution."""

    if interface_state.sample_timestamp_s != observation.sample_timestamp_s:
        raise ValueError("Human and interface estimates must share one sample time")
    state = observation.as_array()
    control_velocity, robot_jacobian = read_once(plant,measurement)
    actual_human = CuffPoseStateWorld(
        HUMAN_CUFF_SITE,
        RigidTransform(
            _rotation("human_rotation_world", interface_state.human_rotation_world),
            _vector("human_position_world_m", interface_state.human_position_world_m, 3),
        ),
        interface_state.human_velocity_world_m_s,
        interface_state.human_angular_velocity_world_rad_s,
    )
    measured_robot = CuffPoseStateWorld(
        ROBOT_CUFF_SITE,
        RigidTransform(
            _rotation(
                "measurement.attachment_rotation_matrix",
                measurement.attachment_rotation_matrix,
            ),
            _vector(
                "measurement.attachment_position_m",
                measurement.attachment_position_m,
                3,
            ),
        ),
        control_velocity.linear_velocity_world_m_s,
        measurement.attachment_angular_velocity_rad_s,
    )
    robot_from_human = (
        measured_robot.world_from_cuff.translation
        - actual_human.world_from_cuff.translation
    )
    measured_robot_model = plant._measured_robot_model
    if robot_jacobian is None:
        measured_robot_model.set_configuration(
            measurement.robot_q_rad, measurement.robot_dq_rad_s
        )
        robot_jacobian = measured_robot_model.rigid_offset_jacobian(
            plant.attachment_from_cuff.translation
        )
    command_context = prepare_executable_command_context(
        attachment_position_m=measured_robot.world_from_cuff.translation,
        attachment_rotation_matrix=measured_robot.world_from_cuff.rotation,
        attachment_velocity_m_s=measured_robot.linear_velocity_world_m_s,
        attachment_angular_velocity_rad_s=(
            measured_robot.angular_velocity_world_rad_s
        ),
        robot_q_rad=measurement.robot_q_rad,
        robot_dq_rad_s=measurement.robot_dq_rad_s,
        neutral_robot_q_rad=plant.neutral_robot_q,
        target_position_m=target.robot_cuff_target.world_from_cuff.translation,
        target_velocity_m_s=target.robot_cuff_target.linear_velocity_world_m_s,
        target_rotation_matrix=target.robot_cuff_target.world_from_cuff.rotation,
        target_angular_velocity_rad_s=(
            target.robot_cuff_target.angular_velocity_world_rad_s
        ),
        robot_attachment_jacobian=robot_jacobian,
        bias_torque_nm=measured_robot_model.bias_torque_nm(),
        torque_limits_nm=plant.torque_limits_nm,
    )
    q = state[:2]
    allocation_matrix = sagittal_allocation_matrix(q, human_model)
    null = sagittal_null_vector(q, human_model)
    human_world_mapping = sagittal_wrench_to_world_matrix(q, human_model)
    reference_transform = wrench_reference_transform_matrix(robot_from_human)
    robot_world_mapping = reference_transform @ human_world_mapping
    robot_allocator = _RobotCuffReferencePointAllocator(
        cuff_allocator, robot_from_human
    )
    filter_context = ExecutableForceFilterContext(
        estimated_state=state.copy(),
        human_model=human_model,
        cuff_allocator=robot_allocator,
        command_context=command_context,
        allocation_matrix=allocation_matrix,
        sagittal_null_vector=null,
        world_mapping=robot_world_mapping,
        world_null_wrench=robot_world_mapping @ null,
    )
    return Stage5LoadedExecutionContext(
        target=target,
        actual_human_cuff=actual_human,
        measured_robot_cuff=measured_robot,
        estimated_interface_state=interface_state,
        robot_from_human_world_m=robot_from_human,
        command_context=command_context,
        safety_filter_context=filter_context,
    )

def robot_joint_control_velocity_snapshot(
    self, measurement: ControllerMeasurement
) -> RobotControlVelocitySnapshot:
    """Return the fresh encoder/Jacobian cuff-center twist without fallback."""

    q = measurement.control_robot_q_rad
    dq = measurement.control_robot_dq_rad_s
    sample_time = measurement.control_velocity_sample_time_s
    if q is None or dq is None or sample_time is None:
        raise ValueError("robot joint control-velocity snapshot is unavailable")
    q = np.asarray(q, dtype=float)
    dq = np.asarray(dq, dtype=float)
    if (
        q.shape != (6,)
        or dq.shape != (6,)
        or not np.all(np.isfinite(q))
        or not np.all(np.isfinite(dq))
        or not np.isfinite(sample_time)
    ):
        raise ValueError("robot joint control-velocity snapshot is nonfinite")
    age_s = float(measurement.arrival_time_s - sample_time)
    if age_s < -1.0e-9 or age_s > CONTROL_DT_S + 1.0e-9:
        raise ValueError(
            f"robot joint control-velocity snapshot is stale: age={age_s:.9g}s"
        )
    self._control_velocity_robot_model.set_configuration(q, dq)
    jacobian = self._control_velocity_robot_model.rigid_offset_jacobian(
        self.attachment_from_cuff.translation
    )
    twist = jacobian @ dq
    snapshot = RobotControlVelocitySnapshot(
        sample_time_s=float(sample_time),
        linear_velocity_world_m_s=twist[:3].copy(),
        angular_velocity_world_rad_s=twist[3:].copy(),
        source=ROBOT_JOINT_CUFF_JACOBIAN_VELOCITY,
    )
    self.last_robot_control_velocity_snapshot = snapshot
    return snapshot, jacobian


def _execute_interval(
    runtime: dict[str, Any],
    *,
    observation: Any,
    interface: Any,
    measurement: Any,
    candidate: HumanWaypointCandidate,
    actuation_enabled: bool,
    mapped_override: Any | None = None,
) -> tuple[Any, dict[str, Any]]:
    plant = runtime["plant"]
    attempt = {"source_sample_time_s": float(observation.sample_timestamp_s),
               "start_physics_s": float(plant.data.time), "native_steps": 0,
               "applied": False, "attempted_reference_q_rad": candidate.q_waypoint_rad.copy()}
    runtime.setdefault("execution_attempts", []).append(attempt)
    runtime["last_execution_attempt"] = attempt
    if runtime.get("plan_to_activate") is not None:
        runtime["plan_lifecycle"].mark_once(runtime["plan_to_activate"], "validation_start_ns")
    contract = runtime["contract"]
    model = runtime["model"]
    transfer = runtime.get("model_transfer")
    mapped = contract.prepare(candidate) if mapped_override is None else mapped_override
    if runtime.get("startup_alignment_active", False) and not runtime.get("alignment_remove_pending"):
        mapped = align_active_startup_reference(runtime, mapped, observation.sample_timestamp_s)
    if mapped.candidate is not candidate:
        raise ValueError("mapped recovery candidate does not match execution candidate")
    preview_context = None

    def preview_transfer_actions(actions: np.ndarray) -> dict[str, np.ndarray]:
        nonlocal preview_context
        if preview_context is None:
            recovery_robot = (mapped.execution_target.robot_cuff_target
                              if candidate.execution_context is WaypointExecutionContext.ACTIVE_RECOVERY
                              else None)
            target = with_explicit_robot_target(
                mapped.execution_target, mapped.reference,
                linear_velocity_world_m_s=(None if recovery_robot is None
                                           else recovery_robot.linear_velocity_world_m_s),
                angular_velocity_world_rad_s=(None if recovery_robot is None
                                              else recovery_robot.angular_velocity_world_rad_s),
            )
            preview_context = build_stage5_loaded_execution_context(
                plant=plant, measurement=measurement, observation=observation,
                interface_state=interface, human_model=model,
                cuff_allocator=runtime["allocator"], target=target,
            )
        preview = preview_context.preview_command_batch(np.asarray(actions, dtype=float))
        return {"force": preview.force_total_n.copy(),
                "moment": preview.moment_total_nm.copy(),
                "torque": preview.joint_torque_command_nm.copy()}

    predecessor = runtime.get("last_command")
    previous_output = (None if predecessor is None else {
        "action": runtime.get("last_executed_generalized_action_nm"),
        "force": predecessor.force_total_n,
        "moment": predecessor.moment_total_nm,
        "torque": predecessor.joint_torque_command_nm,
    })
    clearance_feedback_record = None
    acceleration_request_record = None
    def transform_action(state, acceleration, action, timestamp):
        nonlocal clearance_feedback_record, acceleration_request_record
        if transfer is not None:
            action = transfer.apply(state, acceleration, action, timestamp,
                previous_executed_action_nm=runtime.get("last_executed_generalized_action_nm"),
                previous_action_verified=bool(runtime.get("last_action_executable_verified", False)),
                output_preview=(preview_transfer_actions if transfer.output_envelope is not None else None),
                previous_executed_output=previous_output)
        options = runtime.get("autonomous_recovery_options", {})
        if "requested_acceleration_fraction" in options:
            fraction=float(options["requested_acceleration_fraction"])
            bound=np.asarray(contract.spec.task_joint_acceleration_limit_rad_s2)*fraction
            projected=np.clip(acceleration,-bound,bound)
            correction=(model.inverse_dynamics(state[:2],state[2:],projected)
                        -model.inverse_dynamics(state[:2],state[2:],acceleration))
            acceleration_request_record={"source":"causal estimated-state PD request", "raw_rad_s2":acceleration.copy(),
                "projected_rad_s2":projected.copy(), "internal_bound_rad_s2":bound.copy(),
                "action_correction_nm":correction.copy(), "active":bool(np.any(projected!=acceleration))}
            attempt["acceleration_request_projection"] = acceleration_request_record
            action=action+correction
            acceleration=projected
        incremental_clearance = bool(options.get("incremental_clearance_response", False))
        if incremental_clearance:
            current_motion = runtime["monitor"].latest
            causal_history_ready = (current_motion is not None and current_motion.fast_motion_valid
                and abs(current_motion.sample_timestamp_s-observation.sample_timestamp_s)<=1e-10)
            if causal_history_ready:
                runtime["incremental_clearance_history_initialized"] = True
            elif runtime.get("incremental_clearance_history_initialized",False):
                raise RuntimeError("INCREMENTAL_CLEARANCE_LOST_ALIGNED_CAUSAL_HISTORY")
            else:
                incremental_clearance = False
                attempt["incremental_clearance_initialization"] = {
                    "fallback":"original measured-gap PD-centered correction until first valid causal acceleration history",
                    "source_sample_s":observation.sample_timestamp_s,
                    "synthetic_acceleration_used":False}
        if options.get("clearance_feedback", False) and not incremental_clearance:
            from .clearance_feedback import clearance_acceleration_correction
            correction, clearance_feedback_record = clearance_acceleration_correction(
                model, state, acceleration, interface,
                np.asarray(contract.spec.task_joint_acceleration_limit_rad_s2),
                response_s=float(options.get("clearance_response_s", .04)),
                adverse_acceleration_m_s2=float(options.get("clearance_adverse_acceleration_m_s2", .5)))
            action = action + correction
        task_acceleration_projection = ("incremental_acceleration_fraction" in options
                                       and candidate.execution_context is WaypointExecutionContext.TASK)
        if task_acceleration_projection or incremental_clearance:
            # Local command-response approximation centered on causal measured
            # acceleration. Previous commanded wrench is rebased from its logged
            # source-measured command-reference point to the CURRENT estimated Human point.
            # This cancels constant wrench/model bias but does not model CR12
            # inertia, held-joint-torque geometry change or interface delay.
            sample = runtime["monitor"].latest
            if (sample is None or not sample.fast_motion_valid or
                    abs(sample.sample_timestamp_s-observation.sample_timestamp_s)>1e-10):
                raise RuntimeError("INCREMENTAL_RESPONSE_REQUIRES_ALIGNED_CAUSAL_ACCELERATION")
            preview=preview_transfer_actions(action[None,:])
            human_point=preview_context.actual_human_cuff.world_from_cuff.translation
            previous_offset=runtime["last_command_robot_position_m"]-human_point
            previous_moment=predecessor.moment_total_nm+np.cross(previous_offset,predecessor.force_total_n)
            baseline_force = predecessor.force_total_n
            baseline_record = None
            if options.get('incremental_window_wrench_baseline', False):
                baseline_force, previous_moment, baseline_record = runtime['command_response_history'].average(
                    sample.sample_timestamp_s - sample.fast_alignment_interval_s,
                    sample.sample_timestamp_s, human_point)
            current_moment=preview["moment"][0]+np.cross(preview_context.robot_from_human_world_m,preview["force"][0])
            delta_tau=model.geometry.generalized_input_from_wrench(state[:2],
                preview["force"][0]-baseline_force,current_moment-previous_moment)
            measured_acceleration=sample.fast_motion_acceleration_rad_s2.copy()
            raw=measured_acceleration+np.linalg.solve(model.mass_matrix(state[:2]),delta_tau)
            bound=np.asarray(contract.spec.task_joint_acceleration_limit_rad_s2)*(
                float(options["incremental_acceleration_fraction"]) if task_acceleration_projection else 1.)
            projected=np.clip(raw,-bound,bound) if task_acceleration_projection else raw.copy()
            if incremental_clearance:
                # Same measured gap, gradient, response time, reserve and physical
                # bounds. Change only the response center from the PD request to
                # the aligned causal incremental total-command approximation.
                from .clearance_feedback import clearance_acceleration_correction
                _, clearance_feedback_record = clearance_acceleration_correction(
                    model,state,projected,interface,bound,
                    response_s=float(options.get("clearance_response_s",.04)),
                    adverse_acceleration_m_s2=float(options.get("clearance_adverse_acceleration_m_s2",.5)),
                    protect_conservative_shank=bool(options.get("incremental_conservative_shank",False)))
                projected=np.asarray(clearance_feedback_record["adjusted_acceleration_rad_s2"]).copy()
                clearance_feedback_record["response_center"]="causal_incremental_total_command"
            correction=model.mass_matrix(state[:2])@(projected-raw)
            action=action+correction
            attempt["incremental_acceleration_projection"]={
                "scope":"measured fast acceleration plus nominal incremental command wrench response; not a physical safety certificate",
                "source_sample_s":sample.sample_timestamp_s,"measurement_window_s":sample.fast_alignment_interval_s,
                "consumer":"campaign incremental controller feedback; overrides historical shadow-only consumer classification",
                "previous_command_source_sample_s":runtime["last_command_source_sample_s"],
                "previous_command_receipt_physics_s":runtime["last_command_receipt_physics_s"],
                "previous_receipt_inside_measurement_window":bool(runtime["last_command_receipt_physics_s"]>sample.sample_timestamp_s-sample.fast_alignment_interval_s+1e-12),
                "baseline_scope":"causal measured aggregate response; may mix commands within the 5ms window",
                "window_command_baseline":baseline_record,
                "baseline_command_force_n":baseline_force.copy(),
                "baseline_command_moment_about_current_human_point_nm":previous_moment.copy(),
                "measured_rad_s2":measured_acceleration,"raw_rad_s2":raw,"projected_rad_s2":projected,
                "internal_bound_rad_s2":bound,"action_correction_nm":correction,
                "previous_robot_point_m":runtime["last_command_robot_position_m"].copy(),
                "current_estimated_human_point_m":human_point.copy(),
                "active":bool(np.any(projected!=raw)),"observation_model_version":str(observation.human_model_version),
                "response_model_sequence":runtime.get("model_sequence"),"response_model_beta":model.beta.copy(),
                "response_mass_matrix":model.mass_matrix(state[:2]).copy()}
        if "combined_acceleration_fraction" in options and candidate.execution_context is WaypointExecutionContext.TASK:
            # Quasi-static total commanded cuff wrench, including the existing
            # robot Cartesian feedback. All inputs are current causal estimates
            # and known CR12 command terms; this is not actual/predicted plant truth.
            preview = preview_transfer_actions(action[None,:])
            force, moment = preview["force"][0], preview["moment"][0]
            moment_at_human = moment + np.cross(preview_context.robot_from_human_world_m, force)
            combined_tau = model.geometry.generalized_input_from_wrench(state[:2], force, moment_at_human)
            combined_acceleration = model.continuous_dynamics(state, combined_tau)[2:]
            bound=np.asarray(contract.spec.task_joint_acceleration_limit_rad_s2)*float(options["combined_acceleration_fraction"])
            projected=np.clip(combined_acceleration,-bound,bound)
            correction=(model.inverse_dynamics(state[:2],state[2:],projected)
                        -model.inverse_dynamics(state[:2],state[2:],combined_acceleration))
            action = action + correction
            attempt["combined_acceleration_projection"]={
                "scope":"quasi-static commanded total cuff wrench; excludes robot inertia and interface transient prediction",
                "raw_rad_s2":combined_acceleration.copy(),"projected_rad_s2":projected.copy(),
                "internal_bound_rad_s2":bound.copy(),"action_correction_nm":correction.copy(),
                "active":bool(np.any(projected!=combined_acceleration)),
                "observation_model_version":str(observation.human_model_version),
                "response_model_sequence":runtime.get("model_sequence"),"response_model_beta":model.beta.copy(),
                "scope_gate":"TASK_AFTER_FITTED_HANDOFF"}
            corrected_preview=preview_transfer_actions(action[None,:])
            corrected_force=corrected_preview["force"][0]
            corrected_moment=corrected_preview["moment"][0]+np.cross(preview_context.robot_from_human_world_m,corrected_force)
            corrected_tau=model.geometry.generalized_input_from_wrench(state[:2],corrected_force,corrected_moment)
            corrected_acceleration=model.continuous_dynamics(state,corrected_tau)[2:]
            attempt["combined_acceleration_projection"].update(post_correction_rad_s2=corrected_acceleration.copy(),
                algebraic_residual_rad_s2=(corrected_acceleration-projected).copy())
        if clearance_feedback_record is not None:
            attempt["clearance_feedback"] = clearance_feedback_record
        return action
    # Only the TASK mount supplies a proposal. The original supervisor decides.
    proposal = task_propose(mapped, attempt)
    if proposal is None:
        command_result = contract.command(
            plant=plant,
            measurement=measurement,
            observation=observation,
            interface_state=interface,
            mapped_waypoint=mapped,
            action_transform=transform_action,
        )
    else:
        command_result, computed = proposal
        clearance_feedback_record = computed.clearance
    runtime["supervisor"].bind_loaded_execution(observation, interface, mapped.execution_target)
    decision = runtime["supervisor"].command(
        plant=plant,
        measurement=measurement,
        estimated_state=observation.as_array(),
        human_model=model,
        cuff_allocator=runtime["allocator"],
        track_reference=mapped.reference,
        proposed_action_nm=command_result.generalized_action_nm,
        mpc_status=SAFE_ACTION,
        proposed_filter_result=command_result.filter_result,
    )
    if decision.executable_preview is None:
        runtime["execution_failure"] = {
            "reason": decision.terminate_reason or "NO_EXECUTABLE_COMMAND",
            "sample_timestamp_s": observation.sample_timestamp_s,
            "supervisor": runtime["supervisor"].summary(),
            "decision": {name: getattr(decision, name) for name in (
                "mode", "status", "trigger", "feasible_candidate_count",
                "selected_braking_rate_per_s", "terminate_reason", "safety_filter")},
            "filter": command_result.filter_result.metadata(),
            "proposed_generalized_action_nm": command_result.generalized_action_nm.copy(),
            "clearance_feedback": clearance_feedback_record,
            "candidate": asdict(candidate),
        }
        raise RuntimeError(decision.terminate_reason or "NO_EXECUTABLE_COMMAND")
    command = decision.executable_preview.command
    if proposal is not None and (command is not computed.cmd or decision.mode != "TRACK"):
        raise RuntimeError("NATIVE_SUPERVISOR_DISAGREEMENT")
    if proposal is None and "incremental_acceleration_projection" in attempt:
        record = attempt["incremental_acceleration_projection"]
        human_point=preview_context.actual_human_cuff.world_from_cuff.translation
        previous_moment=record['baseline_command_moment_about_current_human_point_nm']
        final_moment=command.moment_total_nm+np.cross(preview_context.robot_from_human_world_m,command.force_total_n)
        final_delta=model.geometry.generalized_input_from_wrench(observation.as_array()[:2],
            command.force_total_n-record['baseline_command_force_n'],final_moment-previous_moment)
        final_prediction=record["measured_rad_s2"]+np.linalg.solve(model.mass_matrix(observation.as_array()[:2]),final_delta)
        record["final_command_prediction_rad_s2"]=final_prediction.copy()
        record["post_filter_box_satisfied"]=bool(np.all(np.abs(final_prediction)<=record["internal_bound_rad_s2"]+1e-8))
        if clearance_feedback_record is not None and runtime.get("autonomous_recovery_options", {}).get("incremental_clearance_response",False):
            gap_prediction=float(np.asarray(clearance_feedback_record["model_gap_gradient_m_rad"])@final_prediction
                                 +clearance_feedback_record["model_curvature_m_s2"])
            clearance_feedback_record["post_filter_predicted_gap_acceleration_m_s2"]=gap_prediction
            clearance_feedback_record["post_filter_gap_constraint_satisfied"]=bool(
                gap_prediction>=clearance_feedback_record["required_gap_acceleration_m_s2"]-1e-8)
            if "conservative_shank" in clearance_feedback_record:
                shank=clearance_feedback_record["conservative_shank"]
                shank_prediction=float(np.asarray(shank["model_gap_gradient_m_rad"])@final_prediction+shank["model_curvature_m_s2"])
                shank["post_filter_predicted_gap_acceleration_m_s2"]=shank_prediction
                shank["post_filter_constraint_satisfied"]=bool(shank_prediction>=shank["required_gap_acceleration_m_s2"]-1e-8)
    if "combined_acceleration_projection" in attempt:
        force=command.force_total_n
        moment=command.moment_total_nm+np.cross(preview_context.robot_from_human_world_m,force)
        tau=model.geometry.generalized_input_from_wrench(observation.as_array()[:2],force,moment)
        attempt["combined_acceleration_projection"].update(
            selected_command_quasistatic_rad_s2=model.continuous_dynamics(observation.as_array(),tau)[2:].copy(),
            selected_supervisor_mode=str(decision.mode),
            selected_torque_unsaturated=bool(np.allclose(command.joint_torque_command_nm,command.unclipped_joint_torque_nm,rtol=0,atol=1e-10)))
    filter_unchanged = bool(
        command_result.filter_result.status == SAFE_UNCHANGED
        and decision.safety_filter is not None
        and decision.safety_filter.get("status") == SAFE_UNCHANGED
    )
    torque_unsaturated = bool(np.allclose(
        command.joint_torque_command_nm, command.unclipped_joint_torque_nm,
        rtol=0, atol=1e-10,
    ))
    activation_request = runtime.get("plan_to_activate")
    wall = runtime.get("wall_session")
    actual_target_pose = mapped.execution_target.robot_cuff_target.world_from_cuff
    actual_target_check = computed.geom if proposal is not None else (
        None if actual_target_pose is None else tool_increment_certificate(actual_target_pose, actual_target_pose, count=2))
    if wall is not None and actual_target_check is not None and not actual_target_check["feasible"]:
        raise RuntimeError("ACTUAL_LOADED_ROBOT_TARGET_GEOMETRY_REJECTED")
    attempt.update(construction_finish_ns=monotonic_ns(), mode=str(decision.mode),
                   actual_loaded_target_geometry=actual_target_check)

    def commit(receipt):
        # Transaction commit at actual command write, before any native step.
        # Preserve the exact selected wrench on every receipt, including the
        # terminal command and successful writes followed by hook exceptions.
        if wall is not None:
            receipt.update(selected_command_force_total_n=command.force_total_n.copy(),
                           selected_command_moment_total_nm=command.moment_total_nm.copy(),
                           command_source_robot_point_m=measurement.attachment_position_m.copy())
        if 'command_response_history' in runtime:
            history = runtime['command_response_history']
            # Physics receipts are episode-local; response history is continuous.
            # Its monotonically increasing identity is separate from the local
            # index used for TRACK ownership in this epoch.
            response_index = (history.rows[-1]['receipt_index'] + 1
                              if history.rows else 0)
            history.record(float(plant.data.time), observation.sample_timestamp_s,
                command.force_total_n, command.moment_total_nm, measurement.attachment_position_m,
                receipt_index=response_index)
            receipt['session_response_receipt_index'] = response_index
        robot_target = mapped.execution_target.robot_cuff_target
        target_pose = robot_target.world_from_cuff
        if target_pose is not None:
            runtime["last_aligned_robot_reference"] = target_pose
            receipt.update(mode=str(decision.mode), robot_target_position_m=target_pose.translation.copy(),
                robot_target_rotation=target_pose.rotation.copy(),
                target_scope="loaded execution target actually used by TRACK or BRAKE preview, held until next receipt",
                robot_target_geometry=actual_target_check)
        attempt.update(applied=True, apply_ns=receipt["apply_ns"],
                       applied_robot_tau_nm=command.joint_torque_command_nm.copy(),
                       generalized_action_nm=np.asarray(decision.action_nm).copy())
        if transfer is not None:
            transfer.note_execution(
                str(decision.mode), command.joint_torque_command_nm,
                actuation_enabled=actuation_enabled,
                filter_unchanged=filter_unchanged,
                torque_unsaturated=torque_unsaturated,
                desired_force_n=command.force_total_n,
                desired_moment_nm=command.moment_total_nm,
            )
        runtime["last_command"] = command
        if ("incremental_acceleration_fraction" in runtime.get("autonomous_recovery_options", {})
                or runtime.get("autonomous_recovery_options", {}).get("incremental_clearance_response",False)):
            runtime["last_command_robot_position_m"] = measurement.attachment_position_m.copy()
            runtime["last_command_source_sample_s"] = float(observation.sample_timestamp_s)
            runtime["last_command_receipt_physics_s"] = float(plant.data.time)
        runtime["last_action_executable_verified"] = bool(
            actuation_enabled and decision.mode == "TRACK" and filter_unchanged and torque_unsaturated)
        runtime["last_executed_generalized_action_nm"] = np.asarray(decision.action_nm, dtype=float).copy()
        history = getattr(contract, "reference_motion_history", None)
        if isinstance(history, AppliedReferenceMotionHistory):
            if decision.mode == "TRACK":
                history.commit_applied(float(plant.data.time), candidate.q_waypoint_rad, candidate.dq_waypoint_rad_s)
            else:
                history.invalidate(float(plant.data.time))
        if decision.mode == "TRACK":
            receipt.update(q_ref_rad=candidate.q_waypoint_rad.copy(), dq_ref_rad_s=candidate.dq_waypoint_rad_s.copy(),
                           reference_effective_physics_s=float(plant.data.time))
            robot_reference = mapped.execution_target.robot_cuff_target
            runtime["last_aligned_robot_reference"] = robot_reference.world_from_cuff
            emitted = runtime.setdefault("emitted_robot_reference_history", [])
            emitted.append({"time_s": float(plant.data.time), "apply_ns": receipt["apply_ns"],
                "source_sample_time_s": float(observation.sample_timestamp_s), "mode": "TRACK",
                "pose": robot_reference.world_from_cuff,
                "twist": np.r_[robot_reference.linear_velocity_world_m_s,
                               robot_reference.angular_velocity_world_rad_s].copy(),
                "q_ref_rad": candidate.q_waypoint_rad.copy()})
            del emitted[:-3]
            hook = runtime.pop("actual_activation_hook", None)
            if hook is not None:
                hook(receipt)
            progress_hook = runtime.pop("reference_progress_commit", None)
            if progress_hook is not None:
                progress_hook(receipt)
            if runtime.get("alignment_remove_pending"):
                runtime["startup_alignment_active"] = False
                runtime["startup_alignment_record"]["removal"] = {
                    **runtime.pop("alignment_remove_pending"), "apply_ns": receipt["apply_ns"],
                    "actual_physics_time_s": float(plant.data.time)}
        else:
            # A brake receipt is retained, but its attempted TRACK pose is not
            # represented as an actually emitted bridge origin.
            runtime.setdefault("emitted_robot_reference_history", []).clear()
            runtime.pop("reference_progress_commit", None)

    prepared_receipt = None
    def apply_actual():
        if wall is not None:
            wall.apply(command, lambda: plant.apply_executable_command(command),
                       source_sample_time_s=observation.sample_timestamp_s, commit=commit, catchup=False,
                       prepared=prepared_receipt)
        else:
            plant.apply_executable_command(command)
            commit({"apply_ns": monotonic_ns()})

    before_steps = float(plant.data.time)
    try:
        if wall is not None:
            # Fixed-ready mode integrates old ctrl to the completed command event
            # once; it does not chase a moving wall clock before defining readiness.
            if not runtime["autonomous_recovery_options"].get("fixed_command_ready", False):
                wall.catch_up("command_construction_and_validation")
            validator = runtime.get("activation_validator")
            if activation_request is not None and validator is not None:
                if runtime.get("validated_request_id") != activation_request.request_id:
                    validation = validator()
                    runtime["activation_validation"] = validation
                    runtime["validated_request_id"] = activation_request.request_id
                    runtime.setdefault("activation_validations", []).append(validation)
                validation = runtime["activation_validation"]
                if not validation["feasible"]:
                    runtime["plan_lifecycle"].finish(activation_request, "REJECTED", "CURRENT_MODEL_ACTIVATION_REVALIDATION")
                    raise RuntimeError("CURRENT_MODEL_ACTIVATION_REVALIDATION")
                if not runtime["autonomous_recovery_options"].get("fixed_command_ready", False):
                    wall.catch_up("activation_certificate_computation")
                if float(plant.data.time) > validation["phase_deadline_physics_s"]-validation["schedule_duration_s"]+1e-12:
                    runtime["plan_lifecycle"].finish(activation_request, "REJECTED", "ACTUAL_REMAINING_PHASE_TIME")
                    raise RuntimeError("ACTUAL_REMAINING_PHASE_TIME")
            splice_guard = runtime.pop("suffix_splice_apply_guard", None)
            if splice_guard is not None and not splice_guard():
                raise RuntimeError("ROLLING_SUFFIX_STALE_AT_APPLY")
        if wall is not None and actuation_enabled:
            if proposal is not None:
                attempt["actual_reference_motion_check"] = computed.motion
            elif decision.mode == "TRACK":
                attempt["actual_reference_motion_check"] = contract.reference_motion_history.validate_at_apply(
                    candidate.q_waypoint_rad, candidate.dq_waypoint_rad_s, contract.spec.task_joint_acceleration_limit_rad_s2)
            if proposal is None and decision.mode == "TRACK" and runtime["autonomous_recovery_options"].get("receipt_reference_governor", False):
                lo, hi = velocity_box(contract.reference_motion_history, contract.spec.task_joint_acceleration_limit_rad_s2)
                if np.any(candidate.dq_waypoint_rad_s < lo-2e-14) or np.any(candidate.dq_waypoint_rad_s > hi+2e-14):
                    raise RuntimeError("REFERENCE_HOLD_20MS_ACCELERATION_LIMIT")
            check(command, decision.mode, filter_unchanged, torque_unsaturated, actual_target_check)
            prepared_receipt = wall.prepare_apply(command, source_sample_time_s=observation.sample_timestamp_s)
            if decision.mode == "TRACK":
                # The frozen ready/source epochs are untouched. Old-control
                # integration may move the actual 20ms receipt anchor.
                attempt["effective_reference_motion_check"] = contract.reference_motion_history.validate_at_apply(
                    candidate.q_waypoint_rad, candidate.dq_waypoint_rad_s, contract.spec.task_joint_acceleration_limit_rad_s2)
            prepared_receipt.update(validation_model_version=str(observation.human_model_version),
                validation_state=observation.as_array().copy(), validation_reference_q_rad=candidate.q_waypoint_rad.copy(),
                validation_reference_dq_rad_s=candidate.dq_waypoint_rad_s.copy(),
                supervisor_mode=str(decision.mode))
        if actuation_enabled:
            if activation_request is None:
                apply_actual()
            elif decision.mode != "TRACK":
                if runtime["plan_lifecycle"].expired(activation_request):
                    runtime["plan_lifecycle"].finish(activation_request, "EXPIRED", "STALE_PLAN_MAXIMUM_AGE")
                    raise RuntimeError("STALE_PLAN_MAXIMUM_AGE")
                apply_actual()
            else:
                runtime["plan_lifecycle"].activate(activation_request, apply_actual,
                    effective_activation_ns=(None if prepared_receipt is None else prepared_receipt["effective_activation_ns"]),
                    applied_receipt=prepared_receipt)
                runtime.pop("plan_to_activate", None)
                runtime.pop("activation_validator", None)
        else:
            plant.data.ctrl[plant.actuator_ids] = 0.0
            plant.last_joint_torque[:] = 0.0
            if activation_request is not None:
                runtime["plan_lifecycle"].finish(activation_request, "NOT_ACTIVATED", "ACTUATION_DISABLED")
                runtime.pop("plan_to_activate", None)
        if wall is not None:
            wall.next_control_tick()
        else:
            for _ in range(int(round(CONTROL_DT_S / NOMINAL_PHYSICS_DT_S))):
                if hasattr(plant, "step_native"):
                    plant.step_native()
                else:
                    plant.step()
                if "true_physics_monitor" in runtime:
                    runtime["true_physics_monitor"].observe(plant)
        if activation_request is not None and decision.mode != "TRACK" and actuation_enabled:
            runtime["plan_lifecycle"].fallback(activation_request,
                float(plant.data.time)-before_steps, str(decision.mode))
    except BaseException as error:
        attempt["exception"] = f"{type(error).__name__}:{error}"
        if prepared_receipt is not None and not prepared_receipt["applied"]:
            prepared_receipt["cancelled_before_write_reason"] = str(error)
        raise
    finally:
        attempt["end_physics_s"] = float(plant.data.time)
        attempt["native_steps"] = int(round((float(plant.data.time)-before_steps)/NOMINAL_PHYSICS_DT_S))
        attempt["actual_duration_s"] = float(plant.data.time)-before_steps
        attempt["last_actual_robot_tau_nm"] = plant.last_joint_torque.copy()
    jacobian = command.robot_attachment_jacobian
    torque_components = {
        "base": command.unclipped_joint_torque_nm - command.wrench_total_world @ jacobian,
        "position": np.r_[command.force_position_n, command.moment_orientation_nm] @ jacobian,
        "velocity": np.r_[command.force_velocity_n, command.moment_angular_velocity_nm] @ jacobian,
        "allocator": np.r_[command.force_allocator_n, command.moment_allocator_nm] @ jacobian,
        "clipping": command.joint_torque_command_nm - command.unclipped_joint_torque_nm,
    }
    return command, {
        "actual_interval_duration_s": attempt["actual_duration_s"],
        "generalized_action_nm": command_result.generalized_action_nm.copy(),
        "clearance_feedback": clearance_feedback_record,
        "acceleration_request_projection": acceleration_request_record,
        "model_transfer": None if transfer is None else transfer.snapshot(),
        "robot_torque_components": torque_components,
        "desired_acceleration_rad_s2": command_result.desired_human_acceleration_rad_s2.copy(),
        "safety_mode": decision.mode,
        "safety_filter": decision.safety_filter,
        "brake": decision.mode == BRAKE,
        "force_gate": bool(
            command.margin_to_force_gate_n <= 0.0
            or (
                decision.safety_filter is not None
                and decision.safety_filter.get("status") == FILTER_INFEASIBLE
            )
        ),
    }
