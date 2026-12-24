"""Admission of one constant-jerk reference. No execution authority."""
from dataclasses import dataclass

import numpy as np

from light_packet import Denied, verify_motion
from light_policy import LocalPolicy
from local_shank import NODES, shank_curvature, shank_state
from native_integration import model_key
from period44 import DT, H
from traction_mpc_stage5.full3d_adaptive_integration_v1 import rigid_table_reference as geometry


@dataclass
class NormalPacket:
    normal: object
    key: tuple
    source: float


class PhysicalPolicy(LocalPolicy):
    def decide(self, **kw):
        before = len(self.record)
        try:
            return super().decide(**kw)
        finally:
            if len(self.record) > before:
                row = self.record[-1]
                row['start_state_geometry'] = shank_state(kw['x'],
                    kw['scheduler'].clearance_evaluator.envelope, kw['limits'],
                    np.asarray(row['rom']), kw['phase'].sign, kw['phase'].goal,
                    kw['scheduler'].spec.joint_angle_completion_tolerance_rad, held=row['held'])

    def reference_rom(self, rom, offset):
        return rom

    def admit(self, path, scheduler, belief, limits, offset, sign, source, wrench, force_mean):
        row = self.record[-1]
        env = scheduler.clearance_evaluator.envelope
        if 'start_gaps_m' not in row:
            row['start_gaps_m'] = {k: float(v[0]) for k,v in env.margins(path.sample(0).q_rad).items()}
        end = path.sample(H)
        trial = dict(end=[end.q_rad.tolist(),end.dq_rad_s.tolist(),end.ddq_rad_s2.tolist()])
        row.setdefault('geometry_trials', []).append(trial)
        try:
            packet, details = inspect_candidate(path, scheduler, belief, limits, sign, source,
                                                wrench, force_mean, trial=trial)
        except Denied as err:
            trial['rejected'] = str(err)
            raise
        return packet, details


def gap_bounds(envelope, q, velocity_limit, acceleration_limit, step):
    """Lower bound over each interval for every material point on each rigid part."""
    g = envelope.geometry
    gaps = envelope.margins(q)
    hip_speed, knee_speed = velocity_limit
    hip_accel, knee_accel = acceleration_limit
    knee_term = g.thigh_length_m * (hip_accel + hip_speed**2)
    rotation_term = hip_accel + knee_accel + (hip_speed + knee_speed)**2
    mount = geometry.STAGE5_GEOMETRY
    distal_reach = {
        'distal_shank_m': envelope.shank_length_upper_m,
        'sleeve_m': g.cuff_distance_m + geometry.SLEEVE_HALF_LENGTH_M + geometry.SLEEVE_OUTER_RADIUS_M,
        'cuff_bar_m': g.cuff_distance_m + mount.cuff_bar_length_m/2 + mount.cuff_bar_radius_m,
        'cuff_adapter_m': g.cuff_distance_m + np.linalg.norm(mount.end_effector_from_cuff.translation) + .018,
    }
    if set(gaps) != set(distal_reach) | {'proximal_thigh_m'}:
        raise Denied('unexpected clearance components')
    structural = (abs(g.plane_x_world[2]) < 1e-9 and g.plane_z_world[2] > 0
                  and np.all((q[:, 0] >= 0) & (q[:, 0] <= np.pi)))
    acceleration = {k: knee_term + radius*rotation_term for k, radius in distal_reach.items()}
    acceleration['distal_shank_m'] = shank_curvature(envelope, velocity_limit, acceleration_limit)
    acceleration['proximal_thigh_m'] = 0. if structural else knee_term
    # Min over material points commutes with a common lower bound. For each
    # point the error below its straight chord is at most ||z''|| dt² / 8.
    bounds = {k: float(np.min(values) - acceleration[k]*step**2/8) for k, values in gaps.items()}
    if not np.isfinite(list(bounds.values())).all():
        raise Denied('invalid FK clearance')
    return bounds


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
    return NormalPacket(path, model_key(belief, evaluator), source), dict(end_state_geometry=evidence,
        model_gap_lower_m=bounds, mean_force_N=float(force_mean),
        sample_peak_force_N=force, sample_peak_moment_Nm=moment)
