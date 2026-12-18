"""Scientific-only handoff at the existing torque writer and native clock."""
from threading import RLock

import numpy as np

from robot_stop import RobotStop


class StopRequest(Exception):
    """Unwind a pending normal transaction before its first uncommitted write."""


class ExternalExecution:
    def __init__(self, runtime, spec, config, clearance, *, omega=8., direct=False):
        self.rt = runtime
        self.wall = runtime["wall_session"]
        self.plant = runtime["plant"]
        if not self.wall.scientific:
            raise ValueError("OFFLINE_SCIENTIFIC_ONLY")
        self.lock = RLock()
        self.reason = None
        self.first_step = None
        self.rejections = []
        self.human_guard_samples = 0
        self.checked_native_steps = 0
        self.observer_lost = False
        self.spec, self.clearance = spec, clearance
        self.original_capture = self.wall.capture
        self.force_limit = config["cuff_force_limit_n"]
        self.moment_limit = config["cuff_moment_limit_nm"]
        self.service = RobotStop(self.plant.attachment_from_cuff.translation,
                                 min(spec.joint_velocity_completion_tolerance_rad_s), omega, direct)
        now = self.plant.data.time
        layer = runtime["measurement_layer"]
        n = round(spec.hold_duration_s / (self.wall.sensor_steps*self.wall.dt))
        samples = layer._processed[-n-1:]
        receipts = self.wall.applied_commands[-n:]
        if (len(samples) != n+1 or abs(samples[0].sample_time_s-now+spec.hold_duration_s)>1e-9
                or max(np.max(np.abs(m.control_robot_dq_rad_s)) for m in samples) > self.service.low
                or len(receipts) != n or any(not r["applied"] or r["native_steps"] != self.wall.sensor_steps
                                             for r in receipts)
                or abs(receipts[0]["start_physics_s"]-samples[0].sample_time_s)>1e-9
                or abs(receipts[-1]["end_physics_s"]-now)>1e-9):
            raise ValueError("STATIC_LOADED_TARE_UNAVAILABLE")
        torques = np.array([r["command_torque_nm"] for r in receipts])
        self.calibration = dict(first=receipts[0]["receipt_index"], last=receipts[-1]["receipt_index"],
                                mean_nm=torques.mean(axis=0), range_nm=np.ptp(torques, axis=0),
                                max_speed=max(np.max(np.abs(m.control_robot_dq_rad_s)) for m in samples))
        self.service.calibrate(layer.current, now, self.calibration["mean_nm"])
        self._writer = self.plant.apply_executable_command
        self.plant.apply_executable_command = self.normal_write
        self.tick = self.wall.next_control_tick
        self.previous_check = self.wall.stop_check
        self.wall.stop_check = self.watchdog

    def normal_write(self, command):
        with self.lock:
            if self.reason is not None:
                self.rejections.append(dict(time=self.plant.data.time, reason="TRACK_REVOKED"))
                raise PermissionError("TRACK_REVOKED")
            self._writer(command)

    def watchdog(self):
        if self.previous_check:
            self.previous_check()
        if self.reason is not None:
            receipt = self.wall.applied_commands[self.wall.active_receipt_index]
            if (not receipt.get("external_owner") or not receipt["applied"]
                    or receipt["native_steps"] >= self.wall.sensor_steps
                    or self.wall.steps-self.first_step-receipt["external_offset"] != receipt["native_steps"]):
                raise RuntimeError("NO_FRESH_EXTERNAL_TORQUE_FOR_STEP")
            self.checked_native_steps += 1

    def latch(self, reason):
        with self.lock:
            if self.reason is None:
                self.reason = str(reason)
                self.trigger_time = float(self.plant.data.time)
                self.trigger_ns = self.wall.clock()
                self.first_step = self.wall.steps
                self.prior = self.wall.active_receipt_index
                tx = self.rt["stage1g_transaction"]
                tx.revoked = True
                self.rt["stage1g_owner_revoked"] = self.reason
            raise StopRequest(self.reason)

    def sensor_capture(self):
        # Healthy research telemetry keeps its existing independent veto.
        # The robot servo consumes neither the estimate nor the monitor.
        wall = self.wall
        if self.observer_lost:
            reading = self.plant.observe()
            m = self.rt["measurement_layer"].update(reading)
            wall.samples.append(dict(sample_time_s=m.sample_time_s, source_capture_ns=wall.clock(),
                                     host_materialized_ns=wall.clock(), external=True))
        else:
            try:
                reading, m = self.original_capture()
            except (ValueError, RuntimeError):
                if not self.observer_lost:
                    raise
                # Original capture acquired the robot sample before the observer failed.
                reading, m = wall.latest_truth, self.rt["measurement_layer"].current
            last = wall.sampled_estimates[-1] if wall.sampled_estimates else None
            if not self.observer_lost and last and last["sample_time_s"] == m.sample_time_s and last["human_motion_valid"]:
                from traction_mpc_stage5.full3d_adaptive_integration_v1.runtime import task_limit_violation
                state = last["estimated_state"]
                violation = task_limit_violation(self.spec, state[:2], state[2:],
                    last["human_motion_acceleration_rad_s2"], acceleration_authority_valid=True)
                if violation or self.clearance.evaluate(state[:2]) < -1e-9:
                    raise RuntimeError(violation or "SESSION_CLEARANCE_LIMIT")
                self.human_guard_samples += 1
        if (not np.all(np.isfinite(np.r_[m.cuff_force_vector_n,m.cuff_moment_vector_nm]))
                or not 0 <= self.plant.data.time-m.sample_time_s < .100-1e-12):
            raise RuntimeError("CUFF_MEASUREMENT_UNAVAILABLE")
        if np.linalg.norm(m.cuff_force_vector_n)>self.force_limit or np.linalg.norm(m.cuff_moment_vector_nm)>self.moment_limit:
            raise RuntimeError("EXTERNAL_REALIZED_CUFF_LOAD_LIMIT")
        wall.latest_truth = reading
        return reading, m

    def advance(self):
        with self.lock:
            wall = self.wall
            if self.reason is None:
                raise RuntimeError("EXTERNAL_OWNER_NOT_LATCHED")
            now = self.plant.data.time
            idx = wall.active_receipt_index
            prior = wall.applied_commands[idx]
            if abs(prior["end_physics_s"]-now)>1e-10 or prior["native_steps"] != wall.sensor_steps:
                raise RuntimeError("INCOMPLETE_PREVIOUS_ACTUATION")
            m = self.rt["measurement_layer"].current
            cmd = self.service.command(m, now, self.force_limit, self.moment_limit)
            wall.capture = self.sensor_capture
            rec = wall.prepare_apply(cmd, source_sample_time_s=m.control_velocity_sample_time_s)
            rec.update(external_owner=True, external_offset=wall.steps-self.first_step,
                       supervisor_mode=self.service.mode, last_receipt=idx,
                       target=self.service.target, raw_nm=cmd.unclipped_joint_torque_nm,
                       command_equivalent_wrench=cmd.wrench_total_world,
                       measured_cuff_wrench=np.r_[m.cuff_force_vector_n,m.cuff_moment_vector_nm],
                       encoder_q=m.control_robot_q_rad, encoder_v=m.control_robot_dq_rad_s)
            wall.apply(cmd, lambda: self._writer(cmd), source_sample_time_s=m.control_velocity_sample_time_s,
                       prepared=rec)
            self.rt["last_command"] = cmd
            self.tick()
            return rec
