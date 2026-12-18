"""Realised loads, encoder validity and joint speed for simulation termination."""
from dataclasses import replace
import numpy as np
from traction_mpc_stage5.full3d_adaptive_integration_v1.runtime import CR12_VELOCITY_LIMITS_RAD_S
from traction_mpc_stage4.measurement import CausalMeasurementLayer
from traction_mpc_stage3.interface_measurement_contract import robot_interface_sensor_truth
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

def validate(m,cuff,now,force_limit,moment_limit):
    q, v = encoders(m, now)
    if (not cuff.new_sample or not np.isfinite(cuff.sample_time_s)
            or abs(now-cuff.sample_time_s) > 1e-10):
        raise ValueError("CUFF_SAMPLE_NOT_FRESH")
    force, moment = cuff.cuff_force_vector_n, cuff.cuff_moment_vector_nm
    if any(np.shape(x) != (3,) or not np.all(np.isfinite(x)) for x in (force, moment)):
        raise ValueError("CUFF_MEASUREMENT_INVALID")
    if np.linalg.norm(force) > force_limit or np.linalg.norm(moment) > moment_limit:
        raise ValueError("EXTERNAL_REALIZED_CUFF_LOAD_LIMIT")
    if np.any(np.abs(v) > np.asarray(CR12_VELOCITY_LIMITS_RAD_S)+1e-9):
        raise ValueError("CR12_VELOCITY_LIMIT")
