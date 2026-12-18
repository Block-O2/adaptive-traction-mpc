"""Joint feedback for the offline CR12 execution layer. No human or planner inputs."""
from dataclasses import dataclass, replace

import mujoco
import numpy as np
from traction_mpc_stage5.cr12_robot import CR12TorqueRobot
from traction_mpc_stage5.geometry import STAGE5_GEOMETRY
from traction_mpc_stage4.measurement import CausalMeasurementLayer
from traction_mpc_stage3.interface_measurement_contract import robot_interface_sensor_truth


STOP_BETA = 0.8


@dataclass
class TorqueCommand:
    joint_torque_command_nm: np.ndarray
    unclipped_joint_torque_nm: np.ndarray
    force_total_n: np.ndarray
    moment_total_nm: np.ndarray
    feasible: bool
    translational_force_norm_n: float

    @property
    def wrench_total_world(self):
        return np.r_[self.force_total_n, self.moment_total_nm]


def encoders(meas, now):
    ts = meas.control_velocity_sample_time_s
    if ts is None or not np.isfinite(now) or not np.isfinite(ts) or abs(now-ts) > 1e-10 or not meas.new_sample:
        raise ValueError("ROBOT_ENCODER_NOT_FRESH")
    q, v = meas.control_robot_q_rad, meas.control_robot_dq_rad_s
    if any(np.shape(x) != (6,) or not np.all(np.isfinite(x)) for x in (q, v)):
        raise ValueError("ROBOT_ENCODER_INVALID")
    return q, v


class RobotCuffSensor:
    """Independent simulated transducer with the registered sampling and noise options."""
    def __init__(self, plant, case):
        self.read_sensor = lambda: robot_interface_sensor_truth(plant)
        self.case = replace(case, preprocessing_enabled=False)
        self.layer = None

    def sample(self):
        raw = self.read_sensor()
        if raw is None or raw.cuff_wrench_reference_point != 'adapter_cuff_site':
            raise ValueError("CUFF_SENSOR_UNAVAILABLE")
        if self.layer is None:
            self.layer = CausalMeasurementLayer(self.case, raw)
            self.first_time = raw.time_s
            measured = self.layer.current
        else:
            measured = self.layer.update(raw)
        if raw.time_s < self.first_time + self.case.latency_s:
            raise ValueError("CUFF_SAMPLE_NOT_DELIVERED")
        return measured


class RobotStop:
    def __init__(self, mount, velocity_tolerance):
        self.robot = CR12TorqueRobot()
        self.mount = mount
        self.low = velocity_tolerance
        self.omega = 8.
        self.target = None
        self.initial_q = None
        self.mode = "EXTERNAL_STOP"

    def command(self, m, cuff, now, force_limit, moment_limit):
        q, v = encoders(m, now)
        if (not cuff.new_sample or not np.isfinite(cuff.sample_time_s)
                or abs(now-cuff.sample_time_s) > 1e-10):
            raise ValueError("CUFF_SAMPLE_NOT_FRESH")
        force, moment = cuff.cuff_force_vector_n, cuff.cuff_moment_vector_nm
        if any(np.shape(x) != (3,) or not np.all(np.isfinite(x)) for x in (force, moment)):
            raise ValueError("CUFF_MEASUREMENT_INVALID")
        if np.linalg.norm(force) > force_limit or np.linalg.norm(moment) > moment_limit:
            raise ValueError("EXTERNAL_REALIZED_CUFF_LOAD_LIMIT")
        world_from_base = STAGE5_GEOMETRY.world_from_base.rotation
        transmitted_base = np.r_[world_from_base.T @ force, world_from_base.T @ moment]
        self.robot.set_configuration(q, v)
        jac = self.robot.rigid_offset_jacobian(self.mount)
        bias = self.robot.bias_torque_nm()
        if self.initial_q is None:
            self.initial_q = q.copy()
            mass = np.empty((6, 6))
            mujoco.mj_fullM(self.robot.model, self.robot.data, mass)
            np.linalg.cholesky(mass)
            self.kp = mass*self.omega**2
            self.kd = mass*(2*self.omega)
        elif self.mode == "EXTERNAL_STOP" and np.max(np.abs(v)) <= self.low:
            if self.target is None:
                self.target = q.copy()
            self.mode = "EXTERNAL_HOLD"
        feedback = -self.kd @ v
        if self.mode == "EXTERNAL_STOP":
            feedback *= STOP_BETA
        if self.target is not None:
            feedback += self.kp @ (self.target-q)
        # The sensor measures load transmitted by the robot, opposite its external reaction.
        raw = bias + jac.T @ transmitted_base + feedback
        applied = np.clip(raw, -self.robot.torque_limits_nm, self.robot.torque_limits_nm)
        w = np.linalg.solve(jac.T, applied-bias)
        f = float(np.linalg.norm(w[:3]))
        if not np.all(np.isfinite(w)) or f > force_limit or np.linalg.norm(w[3:]) > moment_limit:
            raise ValueError("EXTERNAL_COMMAND_LOAD_GATE")
        if np.any(np.abs(v) > self.robot.velocity_limits_rad_s+1e-9):
            raise ValueError("CR12_VELOCITY_LIMIT")
        return TorqueCommand(applied, raw, world_from_base @ w[:3],
                             world_from_base @ w[3:], True, f)
