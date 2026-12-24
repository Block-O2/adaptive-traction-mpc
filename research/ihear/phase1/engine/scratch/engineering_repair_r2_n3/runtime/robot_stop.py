"""Joint feedback for the offline CR12 execution layer. No human or planner inputs."""
from dataclasses import dataclass

import mujoco
import numpy as np
from traction_mpc_stage5.cr12_robot import CR12TorqueRobot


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
    if ts is None or not np.isfinite(ts) or abs(now-ts) > 1e-10 or not meas.new_sample:
        raise ValueError("ROBOT_ENCODER_NOT_FRESH")
    q, v = meas.control_robot_q_rad, meas.control_robot_dq_rad_s
    if any(np.shape(x) != (6,) or not np.all(np.isfinite(x)) for x in (q, v)):
        raise ValueError("ROBOT_ENCODER_INVALID")
    return q, v


class RobotStop:
    def __init__(self, mount, velocity_tolerance, omega=8.0, direct=False):
        self.robot = CR12TorqueRobot()
        self.mount = mount
        self.low = velocity_tolerance
        self.omega = omega
        self.direct = direct
        self.target = None
        self.initial_q = None
        self.mode = "EXTERNAL_STOP"

    def calibrate(self, m, now, mean_torque):
        q, v = encoders(m, now)
        self.robot.set_configuration(q, v)
        jac = self.robot.rigid_offset_jacobian(self.mount)
        self.load = np.linalg.solve(jac.T, mean_torque-self.robot.bias_torque_nm())

    def command(self, m, now, force_limit, moment_limit):
        q, v = encoders(m, now)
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
            if self.direct:
                self.target = q.copy()
        elif self.mode == "EXTERNAL_STOP" and np.max(np.abs(v)) <= self.low:
            if self.target is None:
                self.target = q.copy()
            self.mode = "EXTERNAL_HOLD"
        feedback = -self.kd @ v
        if self.target is not None:
            feedback += self.kp @ (self.target-q)
        raw = bias + jac.T @ self.load + feedback
        applied = np.clip(raw, -self.robot.torque_limits_nm, self.robot.torque_limits_nm)
        w = np.linalg.solve(jac.T, applied-bias)
        f = float(np.linalg.norm(w[:3]))
        if not np.all(np.isfinite(w)) or f > force_limit or np.linalg.norm(w[3:]) > moment_limit:
            raise ValueError("EXTERNAL_COMMAND_LOAD_GATE")
        if np.any(np.abs(v) > self.robot.velocity_limits_rad_s+1e-9):
            raise ValueError("CR12_VELOCITY_LIMIT")
        return TorqueCommand(applied, raw, w[:3], w[3:], True, f)
