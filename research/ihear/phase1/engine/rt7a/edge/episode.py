from __future__ import annotations
from common import Counter, ExitStack, Path, Rotation, baseline, fixed, handoff, inspect, json, lab, math, now, np, out, patch, pickle, replace, require, rt, stamp, store
from preparation import fn_with_globals, source_key
from traction_mpc_stage5.full3d_adaptive_integration_v1.runtime import ADAPTATION_DT_S, AdaptiveHumanWaypointHWMPCV22, AdaptiveMechanicsScreenV22, Any, BumplessHumanActionTransfer, CONTROL_DT_S, CR12_VELOCITY_LIMITS_RAD_S, CombinedRigidTableClearanceV1, ExecutionMode, GoalTaskState, HumanWaypointFeedbackMPCConfigV1, HumanWaypointFeedbackMPCV1, HumanWaypointMPCShadowContractV1, NOMINAL_PHYSICS_DT_S, PROVISIONAL_LOW_MODERATE_GOAL_TASK, PlanLifecycle, QuinticHumanWaypointSchedulerV1, ReceiptReferenceGovernor, RigidTableReferenceEnvelopeV1, STAGE5_HUMAN, ScientificPhysicsSession, ScientificPlanLifecycle, SensorSupportedTaskClock, SessionClearanceContract, SimulationVersion, StateResidualBeliefUpdaterV22, StateResidualHumanModel, TaskPhase, TerminalSetHumanWaypointPlannerV1, WallPhysicsSession, WaypointExecutionContext, _active_contact_pairs, _bootstrap_fresh_track_reference, _candidate, _geometry_observation, _initialize_loaded_runtime, _jsonable, _quintic_reference, _resume_session_runtime, _shank_bed_contact, _start_applied_reference_history, at_goal, high_rom_config_path, high_rom_deployable_prior, mapped_with_bridge, monotonic_ns, nominal_control_geometry, start_episode, synchronize_request_outcomes, task_limit_violation, validate_recovery_options

from phase_jobs import PrefixJob,pick,preflight,SHOW_KEYS
def pack(s):return pickle.dumps(s,protocol=5)
cold_json=Path(__file__).with_name('dev_a_recovery.json').read_text(encoding='utf8')
class PhysicalSession(ScientificPhysicsSession):
    def __init__(self,front,runtime,*args,**kw):
        self.driver=front
        front.boot(self,runtime)
        # One fixed pre-epoch interval, with no live samples or physics.
        import time
        t0=now()
        time.sleep(2.2)
        front.settle=(t0,now())
        require(runtime['plant'].data.time==0 and not front.engine.active,'PRE_EPOCH')
        super().__init__(runtime,*args,**kw)

    def capture(self,*,initial=False):
        control=self.driver
        if control.entered:return super().capture(initial=initial)
        control.before_sample(self)
        value=super().capture(initial=initial)
        control.after_sample(self)
        return value

    def apply(self,c,write,*,commit=None,prepared=None,**kw):
        return self.driver.apply(self,c,write,commit,prepared,kw)

    def prepare_apply(self,c,*,source_sample_time_s):
        return self.driver.prepare(self,c,source_sample_time_s)

    def next_control_tick(self):
        self.driver.after(self)

def synchronous(*a,**kw):
    kw['process_worker']=False
    life=rt.ScientificPlanLifecycle(*a,**kw)
    def no_worker(*a,**kw):raise RuntimeError('UNEXPECTED_SECOND_WORKER')
    life.submit=no_worker
    return life
def _start_scientific_session_epoch(runtime: dict[str, Any], output_dir: Path,
                                    runtime_capture: dict[str, Any] | None,
                                    host_delay_s: float, start_q: np.ndarray,
                                    resumed: bool) -> ScientificPlanLifecycle:
    plant = runtime["plant"]
    run_identity = str(output_dir.resolve())
    session = PhysicalSession(client,
        runtime, stop_check=(None if runtime_capture is None
                             else runtime_capture.get("stop_check")))
    runtime["wall_session"] = client.resources.owner.wall = session

    def simulation_version():
        return SimulationVersion(
            episode_epoch=run_identity,
            state_version=session.steps + len(session.samples),
            physics_step=session.steps,
            sim_time_s=float(plant.data.time),
            phase_version=len(session.phase_records)-1+int(runtime.get("task_phase_version", 0)),
            human_model_version=str(runtime.get("model_sequence", "population_prior_v1")),
            reference_version=str(len(session.applied_commands)))

    lifecycle = synchronous(
        session, version_provider=simulation_version,
        process_worker=bool(runtime["autonomous_recovery_options"].get(
            "planner_process_worker", False)),
        host_delay_s=host_delay_s)
    runtime["plan_lifecycle"] = client.resources.owner.plan = lifecycle
    # The first epoch creates the measurement layer. Later epochs keep its
    # filter/RNG/delivery history and merely acquire a fresh boundary sample.
    session.capture(initial=not resumed)
    runtime["contract"].reference_motion_history = _start_applied_reference_history(
        runtime, start_q, resumed)
    return lifecycle
def persist_runtime_artifacts(output_dir: Path, capture: dict[str, Any]) -> None:
    """All-outcome artifacts, including pre-task exceptions and pending work."""
    runtime = capture.get("runtime")
    if runtime is None:
        return
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    synchronize_request_outcomes(runtime)
    lifecycle = runtime.get("plan_lifecycle")
    records = [] if lifecycle is None else lifecycle.records()
    payload = {
        "schema": "autonomous_recovery_runtime_artifacts_v1",
        "execution_mode": runtime.get("execution_mode", ExecutionMode.REALTIME_CHARACTERIZATION.value),
        "timing_semantics": ("whole_session_wall_physics_v2" if runtime.get("wall_session") is not None else
                             "monotonic_acquisition_to_command; task worker concurrent with physics; "
                             "commissioning/recovery synchronous; no latency replay"
                             if lifecycle is not None else "historical_latency_replay"),
        "requests": records,
        "planner_worker": (None if lifecycle is None else {
            "backend": "spawned_process" if lifecycle.process_worker else "thread",
            "prewarm": lifecycle.prewarm_record}),
        "offline_support_setup": runtime.get("offline_support_setup"),
        "wall_physics": None if runtime.get("wall_session") is None else runtime["wall_session"].record(),
        "execution_attempts": runtime.get("execution_attempts", []),
        "reference_governor_records": runtime.get("reference_governor_records", []),
        "activation_validations": runtime.get("activation_validations", []),
        "future_handoff_bridges": runtime.get("future_handoff_bridges", []),
        "safe_fallback_events": runtime.get("safe_fallback_events", []),
        "rolling_splice_events": runtime.get("rolling_splice_events", []),
        "return_projection_guards": runtime.get("return_projection_guards", []),
        "return_projection_finalization": runtime.get("return_projection_finalization"),
        "return_commit_attempts": runtime.get("return_commit_attempts", []),
        "causal_tracking_request_snapshots": runtime.get("causal_tracking_request_snapshots", []),
        "sample_supported_dwell": (None if runtime.get("sensor_task_clock") is None
                                   else runtime["sensor_task_clock"].evidence),
        "sample_supported_arrival": (None if runtime.get("sensor_task_clock") is None
                                     else runtime["sensor_task_clock"].arrival_evidence),
        "executor_closed": None if lifecycle is None else lifecycle.closed,
        "execution_failure": runtime.get("execution_failure"),
        "exception": capture.get("exception"),
        "finalization_exception": capture.get("finalization_exception"),
        "trace": runtime.get("trace", []),
        "last_boundary": runtime.get("last_boundary"),
        "commissioning_reference_events": runtime.get("commissioning_reference_events", []),
        "commissioning_cuff_reference_origin": runtime.get("commissioning_cuff_reference_origin"),
        "handoff_boundary_verification": runtime.get("handoff_boundary_verification"),
        "active_recovery_result": runtime.get("active_recovery_result"),
        "startup_alignment": runtime.get("startup_alignment_record"),
        "startup_alignment_geometry_checks": runtime.get("startup_alignment_geometry_checks", []),
        "task_decisions": runtime.get("task_decisions", []),
    }
    import gzip
    exported=_jsonable(payload)
    try:
        text=json.dumps(exported, allow_nan=False)
    except TypeError:
        def walk(t,key=''):
            if isinstance(t,(type(None),bool,str,int,float)):return
            if isinstance(t,dict):
                for k,v in t.items():walk(v,key+'/'+str(k))
            elif isinstance(t,(list,tuple)):
                for i,v in enumerate(t):walk(v,key+'/'+str(i))
            else:raise TypeError((key,type(t).__name__,str(t)[:80]))
        walk(exported)
        raise
    with gzip.open(output_dir / 'runtime_artifacts.json.gz','wt',compresslevel=1) as h:
        h.write(text)
def run_executed_case(output_dir: Path, *, runtime_capture: dict[str, Any] | None = None,
                      **kwargs: Any) -> dict[str, Any]:
    """Run with guaranteed worker cleanup and campaign all-outcome persistence."""
    capture = {} if runtime_capture is None else runtime_capture
    enabled = bool(kwargs.get("autonomous_recovery_options"))
    owner=client.resources.owner
    try:
        return _run_executed_case(output_dir,runtime_capture=capture,**kwargs)
    except BaseException as error:
        owner.stop(error)
        capture["exception"]=f"{type(error).__name__}:{error}"
        raise
    finally:
        owner.end_session()
        if owner.first is not None:capture.setdefault("exception",owner.initial["message"])
        if enabled:
            try:
                persist_runtime_artifacts(output_dir,capture)
                owner.persisted=True
            except BaseException as error:owner.capture(error)
def _run_executed_case(
    output_dir: Path,
    *,
    actuation_enabled: bool = True,
    task_timeout_s: float = 30.0,
    simulate_planning_latency: bool = False,
    qualification_case: dict[str, Any] | None = None,
    qualification_arm: str = "continual_adaptive",
    formal_qualification: bool = False,
    qualification_contract: str | None = None,
    dev_a_recovery: bool = False,
    dev_c_bumpless_transfer: bool = False,
    dev_d_rigid_table_reference: bool = False,
    autonomous_recovery_options: dict[str, Any] | None = None,
    runtime_capture: dict[str, Any] | None = None,
    execution_mode: str = ExecutionMode.REALTIME_CHARACTERIZATION.value,
    scientific_host_delay_s: float = 0.0,
    session_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run physical commissioning and one event-driven OUTBOUND/HOLD/RETURN task."""

    output_dir = Path(output_dir)
    recovery_options = dict(autonomous_recovery_options or {})
    mode = ExecutionMode(execution_mode)
    scientific = mode is ExecutionMode.SCIENTIFIC_SIMULATION
    if scientific and not (recovery_options.get("whole_session_wall_physics")
                           and recovery_options.get("monotonic_async_planning")):
        raise ValueError("scientific mode requires the registered async worker and physical session")
    if not scientific and scientific_host_delay_s:
        raise ValueError("host delay injection is scientific-mode only")
    resumed = session_context is not None and "updater" in session_context
    if session_context is not None and not scientific:
        raise ValueError("continuous session requires SCIENTIFIC_SIMULATION")
    validate_recovery_options(recovery_options)
    if recovery_options and not dev_d_rigid_table_reference:
        raise ValueError("autonomous recovery options require the rigid-table closed-loop path")
    if not math.isfinite(task_timeout_s) or task_timeout_s <= 0.0:
        raise ValueError("task_timeout_s must be finite and positive")
    timeout_intervals = task_timeout_s / CONTROL_DT_S
    if not math.isclose(timeout_intervals, round(timeout_intervals), abs_tol=1.0e-10):
        raise ValueError("task_timeout_s must be an integer multiple of the 5 ms execution period")
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"refusing to overwrite {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    config_path = Path(rt.__file__).resolve().parents[3] / "configs" / "full3d_adaptive_integration_v1" / "development_v1_1.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    transfer_config = None
    if dev_c_bumpless_transfer:
        transfer_path = (Path(rt.__file__).resolve().parents[3] / "configs"
                         / "full3d_adaptive_integration_v1" / "dev_c_bumpless_transfer_v3.json")
        transfer_config = json.loads(transfer_path.read_text(encoding="utf-8"))
        if (transfer_config["schema"] != "dev_c_bumpless_transfer_v3"
                or transfer_config["control_dt_s"] != CONTROL_DT_S
                or transfer_config["value_hook"] != 0.0
                or transfer_config["stale_plan_threshold_s"] != 0.100):
            raise ValueError("DEV-C transfer config changed a registered control contract")
    if qualification_arm not in {"continual_adaptive", "commissioning_only", "fixed_population"}:
        raise ValueError("unknown frozen full3d arm")
    if qualification_case is None and qualification_arm != "continual_adaptive":
        raise ValueError("baseline arm requires an explicit qualification case")
    campaign_qualification = qualification_contract == "autonomous_closed_loop_recovery_v1_fresh48_v1"
    if qualification_contract is not None and not campaign_qualification:
        raise ValueError("unknown qualification contract")
    if campaign_qualification and not (
            formal_qualification and qualification_case is not None and dev_a_recovery
            and dev_d_rigid_table_reference and not dev_c_bumpless_transfer
            and simulate_planning_latency and actuation_enabled and task_timeout_s == 30.0
            and qualification_arm == "continual_adaptive"
            and all(recovery_options.get(k) is True for k in (
                "whole_session_wall_physics", "monotonic_async_planning", "planner_process_worker",
                "fixed_command_ready", "receipt_reference_governor"))):
        raise ValueError("campaign qualification requires its frozen actual closed-loop timing/reference path")
    if formal_qualification and qualification_case is None:
        raise ValueError("formal qualification requires a registered physical case")
    if formal_qualification and dev_a_recovery and not campaign_qualification:
        raise ValueError("DEV-A recovery cases are development evidence, not fresh qualification")
    if formal_qualification and dev_c_bumpless_transfer:
        raise ValueError("DEV-C transfer is development-only pending a new formal preregistration")
    if dev_a_recovery and not simulate_planning_latency:
        raise ValueError("DEV-A requires timing-aware physical planning-delay replay")
    if dev_d_rigid_table_reference and ((formal_qualification and not campaign_qualification) or not dev_a_recovery
                                         or dev_c_bumpless_transfer
                                         or not simulate_planning_latency):
        raise ValueError("DEV-D reference is development-only with DEV-A on, DEV-C off and timing replay")
    physical_human = physical_geometry = None
    control_human = STAGE5_HUMAN
    if qualification_case is not None and qualification_case.get("research_model") == "high_rom_v1":
        control_human = high_rom_deployable_prior()
        config["human_hard_rom_deg"] = [[0.0, 125.0], [0.0, 125.0]]
        config["research_model_config_path"] = str(high_rom_config_path)
    if qualification_case is None:
        spec = PROVISIONAL_LOW_MODERATE_GOAL_TASK
        custom_commissioning = None
    else:
        from traction_mpc_stage5.fresh_qualification_v1.scenario import hidden_plant
        physical_human, physical_geometry, spec, custom_commissioning = hidden_plant(qualification_case)
    start_q = np.asarray(spec.start_return_target_rad, dtype=float)
    if resumed:
        runtime = _resume_session_runtime(session_context, spec)
        plant = runtime["plant"]
    else:
        runtime = _initialize_loaded_runtime("full3d_adaptive_v1", start_q, spec=spec,
            physical_human=physical_human,physical_geometry=physical_geometry,
            control_human=control_human,
            startup_execution_pose_alignment=recovery_options.get("startup_execution_pose_alignment", False),
            exact_cached_plant=recovery_options.get("exact_cached_plant", False))
        plant = runtime["plant"]
    runtime["execution_mode"] = mode.value
    runtime["autonomous_recovery_options"] = recovery_options
    if recovery_options.get('incremental_window_wrench_baseline', False) and not resumed:
        from traction_mpc_stage5.full3d_adaptive_integration_v1.command_response_history import CommandResponseHistory
        history = CommandResponseHistory()
        history.record(float(plant.data.time), runtime['last_command_source_sample_s'],
            runtime['last_command'].force_total_n, runtime['last_command'].moment_total_nm,
            runtime['last_command_robot_position_m'], receipt_index=0)
        runtime['command_response_history'] = history
    if runtime_capture is not None:
        runtime_capture["runtime"] = runtime
    online_timing = bool(recovery_options.get("monotonic_async_planning", False))
    lifecycle = (PlanLifecycle(process_worker=bool(recovery_options.get("planner_process_worker", False)))
                 if online_timing and not scientific else None)
    if lifecycle is not None:
        runtime["plan_lifecycle"] = lifecycle
    # Only static configuration can move across the epoch. The scheduler
    # and planner remain bound after the registered model is confirmed.
    candidate_mode = (qualification_case or {}).get("coordination_candidate")
    if (qualification_case or {}).get("research_model") == "high_rom_v1":
        if candidate_mode == "high_rom_hip_leading_feedback_v1":
            directions = ((1.0, 0.5), (1.0, 0.75), (1.0, 1.0))
        elif candidate_mode in (None, "high_rom_sync_feedback_v1",
                                "synchronous_diagnostic_only_feedback_replanning_active"):
            directions = HumanWaypointFeedbackMPCConfigV1().normalized_coordination_directions
        else:
            raise ValueError("unknown High-ROM coordination candidate")
    else:
        directions = HumanWaypointFeedbackMPCConfigV1().normalized_coordination_directions
    planner_config = HumanWaypointFeedbackMPCConfigV1(mechanics_duration_search=True,
            normalized_coordination_directions=directions)
    parsed_recovery = json.loads(cold_json) if dev_a_recovery else None
    if scientific:
        client.identifier.initialize(runtime)
        client.offline_pose(runtime,spec)
        from transition import Transition
        client.transition=Transition(runtime["contract"],control_human,client.asset_belief,client.pose)
        lifecycle = _start_scientific_session_epoch(
            runtime, output_dir, runtime_capture, scientific_host_delay_s,
            start_q, resumed)
        if resumed:
            runtime["fresh_track_bootstrap"] = _bootstrap_fresh_track_reference(
                runtime, spec, start_q)
    elif recovery_options.get("whole_session_wall_physics", False):
        if not online_timing:
            raise ValueError("whole_session_wall_physics requires monotonic_async_planning")
        runtime["wall_session"] = WallPhysicsSession(runtime, stop_check=(
            None if runtime_capture is None else runtime_capture.get("stop_check")))
        runtime["wall_session"].capture(initial=True)
        runtime["contract"].reference_motion_history = _start_applied_reference_history(
            runtime, start_q, resumed)
    measurement_layer = runtime["measurement_layer"]
    observer = runtime["observer"]
    if qualification_case is not None:
        from traction_mpc_stage5.full3d_adaptive_integration_v1.fast_physics_monitor import FastTruePhysicsMonitor
        runtime["true_physics_monitor"] = FastTruePhysicsMonitor()

    commissioning_waypoints = (
        np.radians(np.asarray(config["commissioning_reference"]["waypoints_deg"], dtype=float))
        if custom_commissioning is None else custom_commissioning
    )
    if qualification_case is not None and not resumed:
        # The first 20 ms must hold the causally reconstructed state that was
        # committed by initial support, not a hidden physical start angle.
        # Subsequent/terminal commissioning targets remain the registered path.
        commissioning_waypoints = commissioning_waypoints.copy()
        commissioning_waypoints[0] = runtime["initial_support_state"][:2]
    prescribed_commissioning_waypoints = commissioning_waypoints.copy()
    commissioning_reference_events: list[dict[str, Any]] = []
    commissioning_planned_segments: set[int] = set()
    cold_job = None
    commissioning_pending_wait_steps = 0
    commissioning_pending_stale = False
    commissioning_delay_elapsed_s = 0.0
    commissioning_envelope: RigidTableReferenceEnvelopeV1 | None = None
    segment_duration = float(config["commissioning_reference"]["segment_duration_s"])
    settle_duration = float(config["commissioning_reference"]["settle_duration_s"])
    history_warmup_s = ADAPTATION_DT_S
    commissioning_duration = (
        history_warmup_s
        + segment_duration * (len(commissioning_waypoints) - 1)
        + settle_duration
    )
    commissioning_samples: list[dict[str, Any]] = []
    trace: list[dict[str, Any]] = []
    runtime["trace"] = trace
    runtime["commissioning_reference_events"] = commissioning_reference_events
    next_identification_time = 0.0
    commissioning_steps = -1 if resumed else int(round(commissioning_duration / CONTROL_DT_S))
    def dev_d_abort_record(reason: str, truth: Any, observation: Any,
                           interface: Any, **details: Any) -> None:
        """Persist the causal boundary plus separately labeled oracle state."""
        record = {
            "reason": reason, "time_s": float(truth.time_s),
            "estimated_state": observation.as_array().copy(),
            "truth_state_evaluation_only": np.concatenate(
                [truth.human_q_rad, truth.human_dq_rad_s]),
            "measured_cuff_position_world_m": interface.human_position_world_m.copy(),
            "measured_cuff_rotation_world": interface.human_rotation_world.copy(),
            "robot_q_rad": truth.robot_q_rad.copy(),
            "robot_dq_rad_s": truth.robot_dq_rad_s.copy(),
            "last_robot_command_nm": runtime["last_command"].joint_torque_command_nm.copy(),
            "reference_events": commissioning_reference_events,
            **details,
        }
        (output_dir / "dev_d_reference_abort.json").write_text(
            json.dumps(_jsonable(record), indent=2, allow_nan=False) + "\n")
    step = 0
    while step <= commissioning_steps:
        truth, measurement = _capture_boundary(runtime)
        observation, interface = observer.update(
            measurement, runtime["model"], human_model_version="population_prior_v1"
        )
        if dev_d_rigid_table_reference:
            observed_sleeve_gap = RigidTableReferenceEnvelopeV1(
                runtime["model"].geometry).measured_sleeve_gap(
                    interface.human_position_world_m, interface.human_rotation_world)
            if observed_sleeve_gap < -1e-9:
                reason = "COMMISSIONING_MEASURED_SLEEVE_PENETRATION"
                dev_d_abort_record(reason, truth, observation, interface,
                                   measured_sleeve_gap_m=observed_sleeve_gap)
                raise RuntimeError(reason)
        elapsed = (float(plant.data.time) if runtime.get("wall_session") is not None else step * CONTROL_DT_S)
        motion_elapsed = max(0.0, elapsed - history_warmup_s
                             - commissioning_delay_elapsed_s)
        segment = min(
            int(motion_elapsed // segment_duration),
            len(commissioning_waypoints) - 2,
        )
        local = motion_elapsed - segment * segment_duration
        if dev_d_rigid_table_reference and commissioning_pending_stale \
                and commissioning_pending_wait_steps == 0:
            reason = "COMMISSIONING_STALE_PLAN_MAXIMUM_AGE"
            dev_d_abort_record(reason, truth, observation, interface)
            raise RuntimeError(reason)
        if (dev_d_rigid_table_reference and elapsed + 1e-12 >= history_warmup_s
                and motion_elapsed < segment_duration * (len(commissioning_waypoints) - 1) - 1e-12
                and segment not in commissioning_planned_segments):
            if commissioning_envelope is None:
                # One causal interface pose does not identify hip/knee geometry.
                # The optional constant offset aligns only the tool-reference
                # center; all limb geometry and structural bounds stay intact.
                commissioning_envelope = RigidTableReferenceEnvelopeV1(
                    runtime["model"].geometry)
                if recovery_options.get("commissioning_cuff_reference_origin", False):
                    commissioning_envelope = commissioning_envelope.with_causal_cuff_reference_origin(
                        observation.as_array()[:2], interface.human_position_world_m,
                        state_sample_time_s=float(observation.sample_timestamp_s),
                        interface_sample_time_s=float(interface.sample_timestamp_s),
                        current_time_s=float(plant.data.time))
                    runtime["commissioning_cuff_reference_origin"] = {
                        "source": "existing causal interface observer pose and aligned prior q estimate",
                        "source_sample_time_s": float(observation.sample_timestamp_s),
                        "q_hat_rad": observation.as_array()[:2].copy(),
                        "cuff_position_world_m": interface.human_position_world_m.copy(),
                        "translation_world_m": commissioning_envelope.cuff_reference_translation_world_m,
                        "anatomical_geometry_identified": False,
                        "limb_geometry_changed": False,
                        "scope": "constant commissioning sleeve/bar/adapter reference center offset only; fitted recovery constructs a fresh zero-offset envelope",
                    }
            envelope = commissioning_envelope
            measured_sleeve_gap_m = envelope.measured_sleeve_gap(
                interface.human_position_world_m, interface.human_rotation_world)
            if cold_job is None:
                cold_job = PrefixJob(client,'COMMISSIONING',locals(),client.leads[0])
                commissioning_pending_wait_steps = cold_job.delay
                commissioning_duration += cold_job.delay*CONTROL_DT_S
                commissioning_steps += cold_job.delay
            elif commissioning_pending_wait_steps == 0:
                timing_request=cold_job.req
                (selection,commissioning_terminal_selection),planning_ms=cold_job.collect(locals())
                event = {"timing_request_id": None if timing_request is None else timing_request.request_id,
                         "segment_index": segment, "request_time_s": timing_request.source_sample_time_s,
                         "measurement_time_s": timing_request.source_sample_time_s,
                         "runtime_ms": planning_ms,
                         "measured_sleeve_gap_m": measured_sleeve_gap_m,
                         "selected": bool(selection["feasible"]),
                         "attempts": selection["attempts"]}
                if commissioning_terminal_selection is not None:
                    event["commissioning_terminal_center"] = commissioning_terminal_selection
                if selection["feasible"]:
                    event["target_q_rad"] = selection["target_q_rad"].copy()
                    event["selected_fraction"] = selection["selected_fraction"]
                    event["hip_lift_rad"] = selection["hip_lift_rad"]
                    event["minimum_path_m"] = selection["path"]["conservative_continuous_lower_m"]
                    event["conservative_nonworsening_shank_escape"] = bool(
                        selection["path"].get("conservative_nonworsening_shank_escape", False))
                commissioning_reference_events.append(event)
                if measured_sleeve_gap_m < -1e-9 or not selection["feasible"]:
                    reason = ("COMMISSIONING_MEASURED_SLEEVE_PENETRATION"
                              if measured_sleeve_gap_m < -1e-9 else
                              "COMMISSIONING_NO_RIGID_TABLE_FEASIBLE_SEGMENT")
                    dev_d_abort_record(reason, truth, observation, interface,
                                       measured_sleeve_gap_m=measured_sleeve_gap_m,
                                       active_reference_origin_q_rad=commissioning_waypoints[segment].copy())
                    raise RuntimeError(reason)
                commissioning_waypoints[segment + 1] = selection["target_q_rad"]
                commissioning_planned_segments.add(segment)
                requested_wait = int(math.ceil(planning_ms / (1000.0 * CONTROL_DT_S)))
                commissioning_pending_stale = False if online_timing else planning_ms > 100.0 + 1e-9
                commissioning_pending_wait_steps = 0 if online_timing else min(max(1, requested_wait), 20)
                if timing_request is not None:
                    runtime["plan_to_activate"] = timing_request
                    if runtime.get("wall_session") is not None:
                        # Segment starts at its emitted rest boundary, not the old
                        # sample time. Waiting consumes physical commissioning time.
                        local = 0.0
                        def on_commissioning_activation(receipt):
                            nonlocal commissioning_delay_elapsed_s, commissioning_duration, commissioning_steps
                            nominal_start = history_warmup_s+segment*segment_duration+commissioning_delay_elapsed_s
                            delay = max(0., float(plant.data.time)-nominal_start)
                            commissioning_delay_elapsed_s += delay
                            commissioning_duration += delay
                            commissioning_steps += int(math.ceil(delay/CONTROL_DT_S))
                            event["actual_segment_start_physics_s"] = float(plant.data.time)
                        runtime["actual_activation_hook"] = on_commissioning_activation
                event["real_pending_control_intervals"] = cold_job.delay
                cold_job = None
                event["deadline_miss"] = commissioning_pending_stale
                commissioning_steps += commissioning_pending_wait_steps
        if dev_d_rigid_table_reference and commissioning_pending_wait_steps > 0:
            q_ref, dq_ref, ddq_ref = (
                commissioning_waypoints[segment], np.zeros(2), np.zeros(2))
        elif elapsed < history_warmup_s:
            q_ref, dq_ref, ddq_ref = (
                commissioning_waypoints[0],
                np.zeros(2),
                np.zeros(2),
            )
        elif motion_elapsed >= segment_duration * (len(commissioning_waypoints) - 1):
            q_ref, dq_ref, ddq_ref = commissioning_waypoints[-1], np.zeros(2), np.zeros(2)
        else:
            q_ref, dq_ref, ddq_ref = _quintic_reference(
                commissioning_waypoints[segment], commissioning_waypoints[segment + 1], local, segment_duration
            )
        phase = TaskPhase.RETURN if segment == len(commissioning_waypoints) - 2 else TaskPhase.OUTBOUND
        position, phi = _geometry_observation(interface)
        if elapsed + 1.0e-12 >= next_identification_time:
            commissioning_samples.append({
                "time_s": float(truth.time_s),
                "human_position_world_m": interface.human_position_world_m.copy(),
                "human_rotation_world": interface.human_rotation_world.copy(),
                "human_velocity_world_m_s": interface.human_velocity_world_m_s.copy(),
                "human_angular_velocity_world_rad_s": interface.human_angular_velocity_world_rad_s.copy(),
                "phi_rad": phi,
                "force_world_n": interface.measured_force_world_n.copy(),
                "moment_world_nm": interface.measured_moment_world_nm.copy(),
            })
            next_identification_time += ADAPTATION_DT_S
        trace.append({
            "stage": "COMMISSIONING",
            "time_s": float(truth.time_s),
            "physics_steps": int(round(truth.time_s / NOMINAL_PHYSICS_DT_S)),
            "q_ref_rad": q_ref.copy(),
            "dq_ref_rad_s": dq_ref.copy(),
            "ddq_ref_rad_s2": ddq_ref.copy(),
            "estimated_state": observation.as_array().copy(),
            "truth_state": np.concatenate([truth.human_q_rad, truth.human_dq_rad_s]),
            "robot_q_rad": truth.robot_q_rad.copy(),
            "robot_dq_rad_s": truth.robot_dq_rad_s.copy(),
            "robot_tau_nm": runtime["last_command"].joint_torque_command_nm.copy(),
            "cuff_position_world_m": measurement.attachment_position_m.copy(),
            "cuff_rotation_world": measurement.attachment_rotation_matrix.copy(),
            "cuff_linear_velocity_world_m_s": measurement.attachment_velocity_m_s.copy(),
            "cuff_angular_velocity_world_rad_s": measurement.attachment_angular_velocity_rad_s.copy(),
            "cuff_force_world_n": interface.measured_force_world_n.copy(),
            "cuff_moment_world_nm": interface.measured_moment_world_nm.copy(),
            "belief_sequence": -1,
            "task_phase": "COMMISSIONING",
            "shank_bed_contact_evaluation_only": _shank_bed_contact(plant),
            "active_contact_pairs_evaluation_only": _active_contact_pairs(plant),
            "terminal_boundary_node": (elapsed >= commissioning_duration if runtime.get("wall_session") is not None else step == commissioning_steps),
            "dev_d_measured_sleeve_gap_m": (
                RigidTableReferenceEnvelopeV1(runtime["model"].geometry).measured_sleeve_gap(
                    interface.human_position_world_m, interface.human_rotation_world)
                if dev_d_rigid_table_reference else float("nan")),
        })
        if (elapsed >= commissioning_duration if runtime.get("wall_session") is not None else step == commissioning_steps):
            trace[-1]["applied_robot_tau_nm"] = np.zeros(6)
            trace[-1]["generalized_action_nm"] = np.zeros(2)
            break
        if scientific and motion_elapsed >= segment_duration * (len(commissioning_waypoints) - 1):
            client.transition.request()
        candidate = _candidate(f"commissioning_{step:05d}", phase, q_ref, dq_ref, spec,
                               WaypointExecutionContext.COMMISSIONING)
        command, execution = _execute_interval(
            runtime,
            observation=observation,
            interface=interface,
            measurement=measurement,
            candidate=candidate,
            # Commissioning always uses the physical CR12 chain.  The bounded
            # no-actuation diagnostic disables only task actuation so it shares
            # the same causally acquired commissioning belief.
            actuation_enabled=True,
        )
        trace[-1]["applied_robot_tau_nm"] = command.joint_torque_command_nm.copy()
        trace[-1]["allocated_wrench_world"] = command.wrench_total_world.copy()
        trace[-1]["generalized_action_nm"] = execution["generalized_action_nm"]
        if dev_d_rigid_table_reference and commissioning_pending_wait_steps > 0:
            commissioning_pending_wait_steps -= 1
            commissioning_delay_elapsed_s += CONTROL_DT_S
        step += 1

    commissioning_duration = (0.0 if resumed else
        float(plant.data.time) if runtime.get("wall_session") is not None
        else commissioning_steps * CONTROL_DT_S)

    old_commissioning_model = runtime["model"]
    if transfer_config is not None:
        runtime["model_transfer"] = BumplessHumanActionTransfer(
            old_commissioning_model, initial_version="population_prior_v1",
            duration_s=float(transfer_config["transfer_duration_s"]),
            small_direct_action_change_nm=float(transfer_config["small_direct_action_change_nm"]),
            duration_policy=transfer_config["duration_policy"],
            output_envelope=transfer_config["output_envelope"],
        )
    old_commissioning_pose = None
    if dev_a_recovery and not resumed and (recovery_options.get("fitted_coordinate_handoff", False)
                           or recovery_options.get("startup_execution_pose_alignment", False)):
        continuity = tail_check(
            trace, runtime.get("emitted_robot_reference_history", []), settle_duration)
        runtime["handoff_boundary_verification"] = continuity
        if not continuity["stationary_verified"]:
            raise RuntimeError("HANDOFF_EMITTED_REFERENCE_NOT_STATIONARY")
        old_commissioning_pose = runtime["emitted_robot_reference_history"][-1]["pose"]
    elif dev_a_recovery and not resumed:
        terminal_support = _candidate(
            "commissioning_terminal_support", TaskPhase.RETURN,
            start_q, np.zeros(2), spec, WaypointExecutionContext.COMMISSIONING,
        )
        old_commissioning_pose = runtime["contract"].prepare(
            terminal_support).reference.world_from_cuff

    if resumed:
        fit = session_context["fit"]
        updater = session_context["updater"]
        commissioning_updates = []
    elif qualification_arm == "fixed_population":
        # Commissioning is still physically executed; the fixed arm deliberately
        # never fits the commissioned observations.  A rejected geometry fit
        # must not selectively turn this structurally fixed arm into a crash.
        fit = None
        commissioning_updates = []
        updater = StateResidualBeliefUpdaterV22(nominal_control_geometry(), rom_human=control_human)
    else:
        fit, updater, commissioning_updates = _fit_and_replay_commissioning(commissioning_samples, control_human)
    if runtime.get("wall_session") is not None:
        runtime["wall_session"].catch_up("commissioning_fit_and_replay")
    belief = updater.snapshot()
    if qualification_arm == "fixed_population":
        belief = replace(belief, geometry_source="FIXED_NOMINAL",
                         dynamics_source="FIXED_NOMINAL", residual_source="FIXED_NOMINAL")
    commissioning_handoff_belief = belief
    runtime["model"] = belief.human_model()
    runtime["model_sequence"] = belief.sequence
    runtime["contract"].human_model = runtime["model"]
    if transfer_config is not None and not dev_a_recovery:
        runtime["model_transfer"].offer(
            runtime["model"], version=f"belief_{belief.sequence}",
            time_s=float(plant.observe().time_s),
        )
    shank_clearance = SessionClearanceContract(runtime["model"].geometry,
        geometry_source=("FIXED_NOMINAL_HIP_AND_THIGH_PLUS_STRUCTURAL_PRIOR_SHANK_LENGTH_SET"
                         if qualification_arm == "fixed_population"
                         else "ONLINE_EFFECTIVE_HIP_AND_THIGH_PLUS_STRUCTURAL_PRIOR_SHANK_LENGTH_SET"))
    clearance = (CombinedRigidTableClearanceV1(
        shank_clearance, RigidTableReferenceEnvelopeV1(runtime["model"].geometry),
        use_monotonic_certificate=bool(recovery_options.get("monotonic_clearance_certificate", False)))
        if dev_d_rigid_table_reference else shank_clearance)
    scheduler = QuinticHumanWaypointSchedulerV1(
        spec,
        runtime["model"],
        reference_period_s=CONTROL_DT_S,
        clearance_evaluator=(clearance if dev_d_rigid_table_reference
                             else clearance.evaluate),
        clearance_source=("DEV_D_CAUSAL_EFFECTIVE_RIGID_TABLE_ENVELOPE"
                          if dev_d_rigid_table_reference else
                          "FIXED_NOMINAL_GEOMETRY_CONSERVATIVE_SHANK_SET"
                          if qualification_arm == "fixed_population" else
                          "ONLINE_EFFECTIVE_GEOMETRY_CONSERVATIVE_SHANK_SET"),
        preserve_task_endpoint_clearance_floor=True,
        require_continuous_nonpenetrating_path=dev_d_rigid_table_reference,
        use_duration_lower_bound=bool(recovery_options.get("duration_lower_bound", False)),
        reference_velocity_fraction=(recovery_options.get("reference_velocity_fraction", .6)
                                     if recovery_options.get("reference_pacing", False) else 1.0),
        reference_acceleration_fraction=(recovery_options.get("reference_acceleration_fraction", .5)
                                         if recovery_options.get("reference_pacing", False) else 1.0),
    )
    planner_type = (TerminalSetHumanWaypointPlannerV1
                    if recovery_options.get("terminal_set_reference", False)
                    else HumanWaypointFeedbackMPCV1)
    planner = planner_type(
        spec,
        scheduler,
        planner_config,
    )
    planner.robust_terminal_center = bool(recovery_options.get("robust_terminal_center", False))
    planner.robust_hold_reference = bool(recovery_options.get("robust_hold_reference", False))
    planner.causal_tracking_offset_clearance = bool(recovery_options.get("causal_tracking_offset_clearance", False))
    # This branch's High-ROM development candidate keeps the existing q lattice
    # and cost, but allows intermediate waypoints to be passed with bounded dq.
    smooth_waypoint_mode = (qualification_case or {}).get("research_model") == "high_rom_v1"
    planner.pass_through_waypoints = smooth_waypoint_mode
    planner.safe_fallback_enabled = bool(smooth_waypoint_mode and online_timing)
    adaptive_planner = AdaptiveHumanWaypointHWMPCV22(planner)

    recovery_result = None
    if dev_a_recovery:
        recovery_config = parsed_recovery
        if recovery_config["schema"] != "full3d_dev_a_recovery_v1" or recovery_config["value_hook"] != 0.0:
            raise ValueError("unexpected DEV-A recovery config")
        if not resumed:
            assert old_commissioning_pose is not None
            recovery_result = _run_dev_a_active_recovery(
                runtime, spec=spec, updater=updater, scheduler=scheduler,
                clearance=clearance, old_model=old_commissioning_model,
                old_robot_cuff_pose=old_commissioning_pose,
                commissioning_segment_duration_s=segment_duration,
                trace=trace, simulate_planning_latency=simulate_planning_latency,
                config={**config, **recovery_config},
            )

    truth, measurement = _capture_boundary(runtime)
    observation, interface=client.reuse_final(runtime,measurement,runtime["model"])
    state = observation.as_array()
    try:
        if recovery_result is not None and not recovery_result["succeeded"]:
            raise ValueError(str(recovery_result["abort_reason"]))
        task_state: GoalTaskState = start_episode(
            spec, state[:2], state[2:], acceleration_authority_valid=False
        )
    except ValueError as error:
        task_state = GoalTaskState(
            phase=TaskPhase.ABORTED,
            phase_elapsed_s=0.0,
            hold_elapsed_s=0.0,
            start_validated=False,
            outbound_hold_completed=False,
            abort_reason=(f"ACTIVE_RECOVERY_ABORTED:{error}"
                          if recovery_result is not None and recovery_result["entered"]
                          else f"REPETITION_START_NOT_SETTLED:{error}" if resumed
                          else f"COMMISSIONING_HANDOFF_NOT_SETTLED:{error}"),
        )

    active_schedule = None
    async_pending: dict[str, Any] | None = None
    prefetch_attempt_schedule = None
    future_handoff_bridges: list[dict[str, Any]] = []
    runtime["future_handoff_bridges"] = future_handoff_bridges
    rolling_splice_events: list[dict[str, Any]] = []
    runtime["rolling_splice_events"] = rolling_splice_events
    rolling_splice_pending = None
    task_expiry_retries = 0
    active_escape = None
    fallback_latch = None
    fallback_bridge = None
    fallback_stop_sample_s = None
    activation_backup = None
    fallback_events = runtime.setdefault("safe_fallback_events", [])
    readiness_hook = (runtime_capture or {}).get("future_result_ready")
    def result_ready(pending_request):
        if not pending_request["future"].done():
            return False
        if scientific:
            return True
        return readiness_hook is None or readiness_hook(pending_request, monotonic_ns())
    def fallback_event(name, **details):
        fallback_events.append(dict(event=name, host_ns=monotonic_ns(),
            physics_s=float(plant.data.time), phase=task_state.phase.value, **details))

    if runtime.get("wall_session") is not None:
        runtime["sensor_task_clock"] = SensorSupportedTaskClock(
            projected_dwell=bool(recovery_options.get('causal_dwell_projection',False)))
    planning_wait: dict[str, Any] | None = None
    schedule_start_time = float(truth.time_s)
    reference_state = (
        np.concatenate([start_q, np.zeros(2)])
        if recovery_result is None or "reference_end_q_rad" not in recovery_result
        else np.concatenate([
            recovery_result["reference_end_q_rad"],
            recovery_result["reference_end_dq_rad_s"],
        ])
    )
    reference_acceleration = (
        np.zeros(2) if recovery_result is None or "reference_end_ddq_rad_s2" not in recovery_result
        else recovery_result["reference_end_ddq_rad_s2"].copy()
    )
    decisions: list[dict[str, Any]] = []
    runtime["task_decisions"] = decisions
    active_decision_index: int | None = None
    transitions: list[dict[str, Any]] = []
    learning_records: list[dict[str, Any]] = []
    pending: dict[str, Any] | None = None
    adaptation_trace: list[dict[str, Any]] = []
    last_adaptation: dict[str, Any] | None = None
    next_adaptation_time = float(truth.time_s) + ADAPTATION_DT_S
    reference_governor = ReceiptReferenceGovernor() if recovery_options.get("receipt_reference_governor", False) else None
    if reference_governor is not None:
        runtime["reference_governor_records"] = reference_governor.records
    phase_previous = task_state.phase
    task_start_time = float(plant.data.time) if runtime.get("wall_session") is not None else float(truth.time_s)
    task_last_physics_time = task_start_time
    if runtime.get("wall_session") is not None:
        runtime["wall_session"].set_phase("TASK", task_timeout_s)
    if qualification_case is not None:
        runtime["true_physics_monitor"].stage = "TASK"
        runtime["true_physics_monitor"].observe(plant, integrated_step=False)
    maximum_steps = int(math.ceil(task_timeout_s / CONTROL_DT_S))
    safety_counts: Counter[str] = Counter()
    executed_interval_count = 0

    return handoff(locals())

def _run_dev_a_active_recovery(
    runtime: dict[str, Any],
    *,
    spec: Any,
    updater: StateResidualBeliefUpdaterV22,
    scheduler: QuinticHumanWaypointSchedulerV1,
    clearance: SessionClearanceContract,
    old_model: StateResidualHumanModel,
    old_robot_cuff_pose: Any,
    commissioning_segment_duration_s: float,
    trace: list[dict[str, Any]],
    simulate_planning_latency: bool,
    config: dict[str, Any],
) -> dict[str, Any]:
    """Bounded measured-feedback recovery before the unchanged task start gate.

    This is a versioned DEV-A execution path.  Commissioning identification is
    already complete; no estimator/update law is run or reset in recovery.
    Timing-aware planning advances the physical plant under the last reference.
    """

    plant = runtime["plant"]
    measurement_layer = runtime["measurement_layer"]
    observer = runtime["observer"]
    contract = runtime["contract"]
    lifecycle = runtime.get("plan_lifecycle")
    options = runtime.get("autonomous_recovery_options", {})
    coordinate_handoff = bool(options.get("fitted_coordinate_handoff", False))
    terminal_selection_enabled = bool(options.get("terminal_set_reference", False))
    target_model = updater.snapshot().human_model()
    belief = updater.snapshot()
    start_q = np.asarray(spec.start_return_target_rad, dtype=float)
    zeros = np.zeros(2)
    if runtime.get("wall_session") is not None:
        runtime["wall_session"].catch_up("active_recovery_phase_entry")
        runtime["wall_session"].set_phase("ACTIVE_RECOVERY", float(spec.phase_timeout_s))
    start_time_s = float(plant.data.time)
    timeout_s = float(spec.phase_timeout_s)
    dwell_s = float(config["settle_persistence_s"])
    minimum_duration_s = float(config["minimum_recovery_segment_duration_s"])
    maximum_age_s = float(config["planning_maximum_age_s"])
    if (not math.isclose(dwell_s, ADAPTATION_DT_S, abs_tol=1e-12)
            or not math.isclose(minimum_duration_s, commissioning_segment_duration_s, abs_tol=1e-12)
            or not math.isclose(maximum_age_s, 0.100, abs_tol=1e-12)):
        raise ValueError("DEV-A recovery config changed an inherited timing contract")
    if "true_physics_monitor" in runtime:
        runtime["true_physics_monitor"].stage = "ACTIVE_RECOVERY"
        runtime["true_physics_monitor"].observe(plant, integrated_step=False)

    prior_support = _candidate("recovery_prior_support", TaskPhase.RETURN,
                               start_q, zeros, spec,
                               WaypointExecutionContext.ACTIVE_RECOVERY)
    new_contract = HumanWaypointMPCShadowContractV1(spec, target_model, runtime["allocator"])
    new_start_pose = client.pose_for(new_contract,prior_support,belief)
    pose_shift_m = float(np.linalg.norm(
        new_start_pose.translation - old_robot_cuff_pose.translation))
    pose_shift_rad = float(np.linalg.norm(
        Rotation.from_matrix(old_robot_cuff_pose.rotation.T @ new_start_pose.rotation).as_rotvec()))
    truth, measurement = _capture_boundary(runtime)
    observation_new, _ = observer.update(
        measurement, target_model, human_model_version=f"belief_{belief.sequence}"
    )
    start_state = observation_new.as_array().copy()
    start_true = np.concatenate([truth.human_q_rad, truth.human_dq_rad_s])
    needs_recovery = bool(
        not at_goal(spec, start_state[:2], start_state[2:], start_q)
        or pose_shift_m > 1e-12 or pose_shift_rad > 1e-12
    )
    result: dict[str, Any] = {
        "schema": "full3d_dev_a_active_recovery_v1",
        "entered": needs_recovery,
        "succeeded": not needs_recovery,
        "abort_reason": None,
        "start_time_s": start_time_s,
        "end_time_s": start_time_s,
        "duration_s": 0.0,
        "start_estimated_state_rad_rad_s": start_state,
        "start_true_state_evaluation_only_rad_rad_s": start_true,
        "end_estimated_state_rad_rad_s": start_state.copy(),
        "end_true_state_evaluation_only_rad_rad_s": start_true.copy(),
        "old_to_new_robot_cuff_pose_shift_m": pose_shift_m,
        "old_to_new_robot_cuff_rotation_shift_rad": pose_shift_rad,
        "model_sequence": belief.sequence,
        "beta_start": belief.beta.copy(),
        "residual_weights_start_nm": belief.state_residual_weights_nm.copy(),
        "beta_update_count_during_recovery": 0,
        "residual_update_count_during_recovery": 0,
        "segments": [],
        "planner_decisions": [],
        "executed_interval_count": 0,
        "settle_persistence_s": dwell_s,
        "maximum_plan_age_s": maximum_age_s,
        "reference_boundary_q_dq_ddq_continuous": True,
        "reference_boundary_jumps": [],
        "pose_bridge_endpoint_continuity": None,
        "first_new_model_command_delta_norm_nm": None,
        "first_new_model_generalized_action_delta_norm_nm": None,
        "force_integral_n_s": 0.0,
        "peak_force_n": 0.0,
        "peak_moment_nm": 0.0,
        "minimum_session_clearance_m": float("inf"),
        "shank_bed_contact_boundary_count_evaluation_only": 0,
        "active_model_at_end": "fitted_belief" if not needs_recovery else "population_prior",
    }
    runtime["active_recovery_result"] = result
    if not needs_recovery:
        if runtime.get("startup_alignment_active", False):
            runtime["alignment_remove_pending"] = {
                "sample_time_s": float(observation_new.sample_timestamp_s),
                "method": "fitted target already matches actual emitted pose",
                "position_match_m": pose_shift_m, "rotation_match_rad": pose_shift_rad}
        if "model_transfer" in runtime:
            runtime["model_transfer"].offer(
                target_model, version=f"belief_{belief.sequence}", time_s=start_time_s
            )
        return result

    # The old screened controller remains active during the first planning
    # delay.  Only the continuous bridge activates the fitted model.
    runtime["model"] = old_model
    contract.human_model = old_model
    scheduler.human_model = target_model
    mechanics_screen = AdaptiveMechanicsScreenV22()
    active_segment: dict[str, Any] | None = None
    pending: dict[str, Any] | None = None
    phase = "CAPTURE"
    model_activated = False
    reference_q = start_state[:2].copy() if coordinate_handoff else start_q.copy()
    old_reference_q = (runtime["emitted_robot_reference_history"][-1]["q_ref_rad"].copy()
                       if coordinate_handoff else start_q.copy())
    result["coordinate_handoff"] = {
        "enabled": coordinate_handoff,
        "old_reference_q_rad": old_reference_q.copy(),
        "new_reference_origin_rad": reference_q.copy(),
        "coordinate_jump_rad": reference_q-old_reference_q,
        "origin_source": "fitted_causal_observation" if coordinate_handoff else "registered_start",
        "emitted_boundary_verification": runtime.get("handoff_boundary_verification"),
        "physical_state_or_history_reset": False,
    }
    recovery_reference_target = start_q.copy()
    if not (terminal_selection_enabled and options.get("recovery_terminal_center") and coordinate_handoff):
        raise ValueError("NOT_NOMINAL_RECOVERY")
    reference_dq = zeros.copy()
    reference_ddq = zeros.copy()
    last_desired_pose = old_robot_cuff_pose
    settle_since_s: float | None = None
    last_generalized_action = np.asarray(
        next((row["generalized_action_nm"] for row in reversed(trace)
              if row["stage"] == "COMMISSIONING" and not row.get("terminal_boundary_node", False)),
        np.zeros(2)), dtype=float)
    prior_command_nm = runtime["last_command"].joint_torque_command_nm.copy()
    maximum_steps = int(math.ceil(timeout_s / CONTROL_DT_S))

    for step in range(maximum_steps + 1):
        first_map = None
        truth, measurement = _capture_boundary(runtime)
        now_s = float(plant.data.time) if runtime.get("wall_session") is not None else float(truth.time_s)
        active_model = target_model if model_activated else old_model
        observation, interface = observer.update(
            measurement, active_model,
            human_model_version=(f"belief_{belief.sequence}" if model_activated
                                 else "population_prior_v1"),
        )
        state = observation.as_array()

        if (active_segment is not None
                and now_s - active_segment["start_time_s"] + 1e-12
                >= active_segment["schedule"].duration_s):
            endpoint = active_segment["schedule"].sample(active_segment["schedule"].duration_s)
            reference_q = endpoint.q_rad.copy()
            reference_dq = endpoint.dq_rad_s.copy()
            reference_ddq = endpoint.ddq_rad_s2.copy()
            if active_segment["kind"] == "CAPTURE":
                # A zero-correction capture already ends at the registered
                # start.  Let the measured-state settle gate decide whether
                # more recovery is needed; do not add a fixed idle segment.
                phase = ("SETTLING" if np.allclose(
                    reference_q, recovery_reference_target, atol=1e-10, rtol=0.0)
                    else "RETURN_TO_START")
            else:
                phase = "SETTLING"
            result["segments"][-1]["actual_end_time_s"] = now_s
            active_segment = None

        if phase == "SETTLING" and active_segment is None and pending is None:
            client.before_handoff(locals())
            if at_goal(spec, state[:2], state[2:], start_q):
                if settle_since_s is None and model_activated:
                    client.preassemble(contract,belief,clearance)
                settle_since_s = now_s if settle_since_s is None else settle_since_s
                if now_s - settle_since_s + 1e-12 >= dwell_s:
                    client.success_edge(runtime,measurement,observation,interface)
                    result["succeeded"] = True
                    break
            else:
                settle_since_s = None
                phase = "CAPTURE"

        if now_s - start_time_s + 1e-12 >= timeout_s:
            result["abort_reason"] = "ACTIVE_RECOVERY_TIMEOUT"
            break

        if active_segment is None and pending is None and phase in ("CAPTURE", "RETURN_TO_START"):
            if now_s + minimum_duration_s > start_time_s + timeout_s + 1e-12:
                result["abort_reason"] = "ACTIVE_RECOVERY_TIMEOUT"
                break
            # The current measured lag determines a symmetric correction
            # waypoint about the registered start.  Scheduling *toward* the
            # lagging physical state would reward tracking error and can place
            # the reference below the unchanged task-endpoint clearance floor.
            # The emitted reference, not physical q, remains the C2 origin.
            target_observation, target_interface = observer.update(
                measurement, target_model, human_model_version=f"belief_{belief.sequence}"
            )
            prefix_job=PrefixJob(client,'ACTIVE_RECOVERY',locals(),client.leads[1])
            pending=dict(job=prefix_job,remaining_wait_steps=prefix_job.delay)
        if pending is not None and pending["remaining_wait_steps"]==0 and 'job' in pending:
            timing_request=pending["job"].req
            outputs,planning_ms=pending["job"].collect(locals())
            if pending["job"].token.get("select_terminal"):
                attempts,selected,selection=outputs
                if not selection["feasible"]:raise ValueError("RECOVERY_TARGET")
                recovery_reference_target = np.asarray(selection["reference_target_rad"]).copy()
                result["terminal_reference_selection"]=selection
                from livebind import bind_entry
                bind_entry(client,recovery_reference_target,plant)
            else:
                attempts,selected=outputs
            client.current_proof=pending["job"].token["geometry"]
            if selected is None:
                if timing_request is not None:
                    lifecycle.finish(timing_request, "FAILED", "ACTIVE_RECOVERY_NO_FEASIBLE_SEGMENT")
                result["planner_decisions"].append({
                    "request_time_s": timing_request.source_sample_time_s, "runtime_ms": planning_ms,
                    "candidate_attempts": attempts, "selected": None,
                })
                result["abort_reason"] = "ACTIVE_RECOVERY_NO_FEASIBLE_SEGMENT"
                break
            planned_candidate, schedule, screen, bridge, packet = selected
            plan_age_s = now_s - timing_request.source_sample_time_s
            delay_steps = 0
            client.atom=(source_key(belief,planned_candidate,schedule,mechanics_screen),pack(screen))
            if bridge is not None:
                target_observation,target_interface=observer.update(
                    measurement,target_model,human_model_version=f"belief_{belief.sequence}")
                label=planned_candidate.label
                if packet is None or not coordinate_handoff:raise ValueError("ACTIVATION_PACKET")
                first_map, endpoint_check = packet
                preview_value=client.preview_packet(first_map, endpoint_check, **pick(SHOW_KEYS,locals()))
                client.previews.append(dict(source_s=timing_request.source_sample_time_s,now=now_s,**preview_value))
            pending = {
                "timing_request": timing_request,
                "kind": phase, "candidate": planned_candidate, "schedule": schedule,
                "bridge": bridge, "request_time_s": timing_request.source_sample_time_s,
                "planning_runtime_ms": planning_ms,
                "plan_age_s": plan_age_s,
                "remaining_wait_steps": min(delay_steps, int(round(maximum_age_s / CONTROL_DT_S))),
                "deadline_miss": plan_age_s > maximum_age_s + 1e-12,
                "screen": screen,
            }
            result["planner_decisions"].append({
                "timing_request_id": None if timing_request is None else timing_request.request_id,
                "label": planned_candidate.label, "request_time_s": timing_request.source_sample_time_s,
                "request_measurement_time_s": timing_request.source_sample_time_s,
                "runtime_ms": planning_ms, "plan_age_s": plan_age_s,
                "stale": pending["deadline_miss"],
                "candidate_attempts": attempts,
                "mechanics_screen": screen,
            })

        if pending is not None and pending["remaining_wait_steps"] == 0:
            if pending["deadline_miss"]:
                result["abort_reason"] = "ACTIVE_RECOVERY_STALE_PLAN_MAXIMUM_AGE"
                break
            boundary = pending["schedule"].sample(0.0)
            jumps = {
                "q_rad": (boundary.q_rad - reference_q).copy(),
                "dq_rad_s": (boundary.dq_rad_s - reference_dq).copy(),
                "ddq_rad_s2": (boundary.ddq_rad_s2 - reference_ddq).copy(),
            }
            result["reference_boundary_jumps"].append(jumps)
            if any(np.max(np.abs(value)) > 1e-10 for value in jumps.values()):
                result["reference_boundary_q_dq_ddq_continuous"] = False
                result["abort_reason"] = "ACTIVE_RECOVERY_REFERENCE_DISCONTINUITY"
                break
            if not model_activated:
                prior_command_nm = runtime["last_command"].joint_torque_command_nm.copy()
                model_activated = True
                if runtime.get("startup_alignment_active", False):
                    runtime["alignment_remove_pending"] = {
                        "sample_time_s": float(observation.sample_timestamp_s),
                        "method": "continuous actual-emitted-pose to fitted unshifted model bridge",
                        "coordinate_handoff_enabled": coordinate_handoff}
                runtime["model"] = target_model
                contract.human_model = target_model
                if "model_transfer" in runtime:
                    runtime["model_transfer"].offer(
                        target_model, version=f"belief_{belief.sequence}", time_s=now_s
                    )
                observation, interface = observer.update(
                    measurement, target_model,
                    human_model_version=f"belief_{belief.sequence}",
                )
                state = observation.as_array()
            active_segment = {
                **pending,
                "start_time_s": now_s,
            }
            result["segments"].append({
                "label": pending["candidate"].label,
                "kind": pending["kind"],
                "start_time_s": now_s,
                "duration_s": pending["schedule"].duration_s,
                "origin_reference_q_rad": reference_q.copy(),
                "target_q_rad": pending["candidate"].q_waypoint_rad.copy(),
                "bridge_endpoint_jumps": (
                    None if pending["bridge"] is None
                    else endpoint_check
                ),
            })
            if pending["bridge"] is not None:
                result["pose_bridge_endpoint_continuity"] = endpoint_check
            if pending.get("timing_request") is not None:
                runtime["plan_to_activate"] = pending["timing_request"]
                runtime["activation_validator"] = lambda: validate_activation(
                    belief=belief, request_sequence=belief.sequence, schedule=active_segment["schedule"],
                    clearance=clearance, phase=TaskPhase.RETURN, request_phase=TaskPhase.RETURN,
                    remaining_s=start_time_s+timeout_s-float(plant.data.time),
                    reference_state=np.r_[reference_q, reference_dq], now_physics_s=float(plant.data.time))
                def on_recovery_activation(receipt):
                    active_segment["start_time_s"] = float(plant.data.time)
                    result["segments"][-1]["start_time_s"] = float(plant.data.time)
                runtime["actual_activation_hook"] = on_recovery_activation
            pending = None

        if active_segment is not None:
            elapsed = min(now_s - active_segment["start_time_s"],
                          active_segment["schedule"].duration_s)
            sample = active_segment["schedule"].sample(max(0.0, elapsed))
            reference_q = sample.q_rad.copy()
            reference_dq = sample.dq_rad_s.copy()
            reference_ddq = sample.ddq_rad_s2.copy()
            subphase = active_segment["kind"]
        else:
            subphase = "PLANNING_WAIT" if pending is not None else "SETTLING"

        split = runtime["monitor"].update(
            sample_timestamp_s=observation.sample_timestamp_s,
            estimated_dq_rad_s=state[2:],
            cuff_force_world_n=interface.measured_force_world_n,
            cuff_moment_world_nm=interface.measured_moment_world_nm,
            interface_translation_human_m=interface.displacement_human_m,
            interface_velocity_human_m_s=interface.velocity_human_m_s,
            interface_rotation_human_rad=interface.rotation_error_human_rad,
            interface_angular_velocity_human_rad_s=interface.angular_velocity_human_rad_s,
            command_wrench_world=runtime["last_command"].wrench_total_world,
            robot_joint_torque_command_nm=runtime["last_command"].joint_torque_command_nm,
        )
        authority = runtime["authority"].evaluate(split)
        reason = authority.abort_reason if authority.violation else None
        if reason is None:
            reason = task_limit_violation(
                spec, state[:2], state[2:],
                split.human_motion_acceleration_rad_s2,
                acceleration_authority_valid=split.human_motion_valid,
            )
        force_norm = float(np.linalg.norm(interface.measured_force_world_n))
        moment_norm = float(np.linalg.norm(interface.measured_moment_world_nm))
        if reason is None and force_norm > float(config["cuff_force_limit_n"]) + 1e-9:
            reason = "REALIZED_CUFF_FORCE_LIMIT"
        if reason is None and moment_norm > float(config["cuff_moment_limit_nm"]) + 1e-9:
            reason = "REALIZED_CUFF_MOMENT_LIMIT"
        if reason is None and np.any(np.abs(measurement.robot_dq_rad_s)
                                     > CR12_VELOCITY_LIMITS_RAD_S + 1e-9):
            reason = "CR12_VELOCITY_LIMIT"
        robot_bounds = plant.model.jnt_range[plant.robot_joint_ids]
        if reason is None and np.any((measurement.robot_q_rad < robot_bounds[:, 0] - 1e-9)
                                     | (measurement.robot_q_rad > robot_bounds[:, 1] + 1e-9)):
            reason = "CR12_POSITION_LIMIT"
        session_clearance = float(clearance.evaluate(state[:2]))
        if reason is None and session_clearance < -1e-9:
            reason = "SESSION_CLEARANCE_LIMIT"

        candidate = _candidate(f"recovery_execute_{step:05d}", TaskPhase.RETURN,
                               old_reference_q if coordinate_handoff and not model_activated else reference_q,
                               reference_dq, spec,
                               WaypointExecutionContext.ACTIVE_RECOVERY if model_activated
                               else WaypointExecutionContext.COMMISSIONING)
        try:
            if first_map is not None:
                mapped=client.promotion(first_map, contract, candidate, active_segment, elapsed,
                                        reference_q, reference_dq, reference_ddq, new_contract)
            elif step==0 and coordinate_handoff and not model_activated and active_segment is None:
                mapped=client.transition.old_mapping(contract,candidate,
                    stationary=runtime["handoff_boundary_verification"]["stationary_verified"],
                    prior=runtime["model"] is old_model and contract.human_model is old_model,
                    oracle=client.crosscheck)
            else:
                mapped = contract.prepare(candidate)
            if first_map is None and active_segment is not None and active_segment["bridge"] is not None:
                mapped = mapped_with_bridge(
                    mapped, candidate, reference_q, reference_dq, reference_ddq,
                    active_segment["bridge"], elapsed,
                )
            desired = mapped.reference.world_from_cuff
            desired_twist = np.r_[
                mapped.execution_target.robot_cuff_target.linear_velocity_world_m_s,
                mapped.execution_target.robot_cuff_target.angular_velocity_world_rad_s,
            ]
        except (ValueError, RuntimeError) as error:
            # No successful boundary exists after this fault. Propagate the original exception.
            client.resources.owner.stop(error)
            result["abort_reason"] = f"ACTIVE_RECOVERY_MAPPING:{error}"
            raise

        row = {
            "stage": "ACTIVE_RECOVERY", "task_phase": "ACTIVE_RECOVERY",
            "recovery_subphase": subphase, "time_s": float(truth.time_s),
            "source_sample_time_s": float(observation.sample_timestamp_s),
            "control_boundary_physics_s": now_s,
            "reference_proposal_physics_s": now_s,
            "physics_steps": int(round(float(truth.time_s) / NOMINAL_PHYSICS_DT_S)),
            "q_ref_rad": candidate.q_waypoint_rad.copy(), "dq_ref_rad_s": reference_dq.copy(),
            "ddq_ref_rad_s2": reference_ddq.copy(),
            "estimated_state": state.copy(),
            "truth_state": np.concatenate([truth.human_q_rad, truth.human_dq_rad_s]),
            "robot_q_rad": truth.robot_q_rad.copy(),
            "robot_dq_rad_s": truth.robot_dq_rad_s.copy(),
            "robot_tau_nm": runtime["last_command"].joint_torque_command_nm.copy(),
            "cuff_position_world_m": measurement.attachment_position_m.copy(),
            "cuff_rotation_world": measurement.attachment_rotation_matrix.copy(),
            "cuff_linear_velocity_world_m_s": measurement.attachment_velocity_m_s.copy(),
            "cuff_angular_velocity_world_rad_s": measurement.attachment_angular_velocity_rad_s.copy(),
            "cuff_force_world_n": interface.measured_force_world_n.copy(),
            "cuff_moment_world_nm": interface.measured_moment_world_nm.copy(),
            "desired_cuff_position_world_m": desired.translation.copy(),
            "desired_cuff_rotation_world": desired.rotation.copy(),
            "desired_cuff_twist_world": desired_twist.copy(),
            "belief_sequence": belief.sequence if model_activated else -1,
            "model_version": observation.human_model_version,
            "selected_schedule_label": (
                active_segment["candidate"].label if active_segment is not None else subphase
            ),
            "shank_clearance_session_m": (
                clearance.shank_contract.evaluate(state[:2])
                if isinstance(clearance, CombinedRigidTableClearanceV1)
                else session_clearance),
            "dev_d_envelope_clearance_m": (
                session_clearance if isinstance(clearance, CombinedRigidTableClearanceV1)
                else float("nan")),
            "shank_bed_contact_evaluation_only": _shank_bed_contact(plant),
            "active_contact_pairs_evaluation_only": _active_contact_pairs(plant),
            "actual_acceleration_rad_s2": split.human_motion_acceleration_rad_s2.copy(),
            "actual_acceleration_valid": split.human_motion_valid,
            "acceleration_violation": authority.violation,
            "interval_force_cost_n_s": 0.0 if reason is not None else force_norm * CONTROL_DT_S,
            "terminal_boundary_node": reason is not None,
        }
        if reason is not None:
            row["applied_robot_tau_nm"] = np.zeros(6)
            row["generalized_action_nm"] = np.zeros(2)
            trace.append(row)
            result["abort_reason"] = reason
            break
        try:
            command, execution = _execute_interval(
                runtime, observation=observation, interface=interface,
                measurement=measurement, candidate=candidate,
                actuation_enabled=True, mapped_override=mapped,
            )
        except (RuntimeError, ValueError) as error:
            # No successful boundary exists after this fault. Propagate the original exception.
            client.resources.owner.stop(error)
            result["abort_reason"] = f"ACTIVE_RECOVERY_LOW_LEVEL_EXECUTION:{error}"
            row.update(runtime.get("last_execution_attempt", {}))
            row["terminal_boundary_node"] = True
            client.resources.owner.cleanup(trace.append,row)
            raise
        if model_activated and result["first_new_model_command_delta_norm_nm"] is None:
            result["first_new_model_command_delta_norm_nm"] = float(np.linalg.norm(
                command.joint_torque_command_nm - prior_command_nm
            ))
            result["first_new_model_generalized_action_delta_norm_nm"] = float(np.linalg.norm(
                execution["generalized_action_nm"] - last_generalized_action
            ))
        row["applied_robot_tau_nm"] = command.joint_torque_command_nm.copy()
        row["allocated_wrench_world"] = command.wrench_total_world.copy()
        row["generalized_action_nm"] = execution["generalized_action_nm"].copy()
        row["model_transfer"] = execution["model_transfer"]
        row["robot_torque_components"] = execution["robot_torque_components"]
        row["safety_mode"] = str(execution["safety_mode"])
        trace.append(row)
        result["executed_interval_count"] += 1
        result["force_integral_n_s"] += force_norm * CONTROL_DT_S
        result["peak_force_n"] = max(result["peak_force_n"], force_norm)
        result["peak_moment_nm"] = max(result["peak_moment_nm"], moment_norm)
        result["minimum_session_clearance_m"] = min(
            result["minimum_session_clearance_m"], session_clearance
        )
        result["shank_bed_contact_boundary_count_evaluation_only"] += int(
            row["shank_bed_contact_evaluation_only"]
        )
        last_desired_pose = desired
        if pending is not None:
            pending["remaining_wait_steps"] -= 1

    truth, measurement = _capture_boundary(runtime)
    if not model_activated:
        runtime["model"] = target_model
        contract.human_model = target_model
    if result['succeeded']:
        final_observation,_=client.reuse_final(runtime,measurement,target_model)
    else:
        # A failed recovery has no handoff sample. Do not consult success-only state.
        raise RuntimeError(result["abort_reason"] or "ACTIVE_RECOVERY_TIMEOUT")
    result["end_time_s"] = float(truth.time_s)
    result["duration_s"] = result["end_time_s"] - start_time_s
    result["end_estimated_state_rad_rad_s"] = final_observation.as_array().copy()
    result["end_true_state_evaluation_only_rad_rad_s"] = np.concatenate(
        [truth.human_q_rad, truth.human_dq_rad_s]
    )
    result["beta_end"] = updater.dynamics.beta.copy()
    result["residual_weights_end_nm"] = updater.weights_nm.copy()
    result["active_model_at_end"] = "fitted_belief"
    result["reference_end_q_rad"] = reference_q.copy()
    result["reference_end_dq_rad_s"] = reference_dq.copy()
    result["reference_end_ddq_rad_s2"] = reference_ddq.copy()
    result["desired_cuff_end_position_world_m"] = last_desired_pose.translation.copy()
    if not result["succeeded"] and result["abort_reason"] is None:
        result["abort_reason"] = "ACTIVE_RECOVERY_TIMEOUT"
    return result


def start(front,callback):
    global client, handoff, _fit_and_replay_commissioning, _capture_boundary, tail_check, _execute_interval, validate_activation
    client=front
    handoff=callback
    front.initial_maps=[]
    front.edge_checks=[]
    _capture_boundary=front.resources.fresh
    tail_check=front.tail_check
    _execute_interval=front.execute_interval
    validate_activation=front.activate
    from liveid import LiveID,case_for
    from livebind import bind_live
    fixed();par=baseline.params()
    assert par['qualification_arm']=='commissioning_only' and par['execution_mode']=='SCIENTIFIC_SIMULATION'
    assert par['autonomous_recovery_options']==lab.q0['autonomous_recovery_options']
    store('options.json',par['autonomous_recovery_options'])
    par['qualification_case']=case_for(lab.case['case'])
    log=front.identifier=LiveID(rt,out)
    front.asset_belief=lab.belief
    def identify(samples,prior):
        fit,u,updates=log.fit(samples,prior)
        # Match the transport representation of the live fit in both processes.
        prev=log.at_fit
        log.at_fit=pickle.loads(pickle.dumps(prev,protocol=5))
        assert prev.value_state_record()==log.at_fit.value_state_record()
        bind_live(log.at_fit)
        # The original task expects snapshot identity as well as value.
        # Updates after this point are prohibited by commissioning_only.
        original=u.snapshot
        def current():
            assert u.sequence==log.at_fit.sequence
            return log.at_fit
        u.snapshot=current
        log.final_snapshot=original
        return fit,u,updates
    _fit_and_replay_commissioning=identify
    try:
        print('commissioning live',now(),flush=True)
        return run_executed_case(out/'native',**par)
    finally:
        if hasattr(log,'final_snapshot'):log.up.snapshot=log.final_snapshot
        log.finish()
        store('end_host.json',stamp())
