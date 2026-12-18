"""Stage1E schedule and belief identity used by the isolated R1 native path."""
from dataclasses import dataclass, replace
from types import SimpleNamespace
import hashlib
import pickle

import numpy as np
from phase_coordinates import Phase
from reference_kernel import Plan, extrema
from traction_mpc_stage5.human_waypoint_scheduler import ScheduledHumanReferenceSample
from traction_mpc_stage5.human_waypoint_shadow import HumanWaypointCandidate
from traction_mpc_stage5.full3d_adaptive_integration_v1.activation_validation import clearance_geometry_signature


def model_key(belief, clearance):
    return (belief.sequence, hashlib.sha256(pickle.dumps(belief, protocol=5)).hexdigest(),
            clearance_geometry_signature(clearance))


@dataclass(frozen=True)
class PolynomialSchedule:
    plan: Plan
    coordinates: Phase
    candidate: object
    reference_period_s: float = .005
    version: str = 'stage1e_polynomial_v1_RESEARCH_ONLY'

    @property
    def duration_s(self): return self.plan.duration

    def sample(self, t):
        if not np.isfinite(t) or t < 0: raise ValueError('invalid physical reference time')
        return ScheduledHumanReferenceSample(*self.coordinates.physical(self.plan.sample(t)))

    @property
    def digest(self):
        return hashlib.sha256(repr((self.plan, self.coordinates.start.tolist(),
            self.coordinates.goal.tolist(), self.candidate.phase.value, self.version)).encode()).hexdigest()

    def bounds(self, derivative=0, offset=None):
        low, high = np.full(2, np.inf), np.full(2, -np.inf)
        offset = np.zeros(2) if offset is None else np.asarray(offset)
        for piece in self.plan.pieces:
            for i, poly in enumerate(piece.positions):
                physical = self.coordinates.sign[i]*poly
                if derivative == 0: physical += self.coordinates.start[i]+offset[i]
                lo, hi = extrema(physical.deriv(derivative)/piece.duration**derivative)
                low[i], high[i] = min(low[i], lo), max(high[i], hi)
        return low, high

    @property
    def maximum_reference_velocity_rad_s(self):
        lo, hi = self.bounds(1); return np.maximum(np.abs(lo), np.abs(hi))

    @property
    def maximum_reference_acceleration_rad_s2(self):
        lo, hi = self.bounds(2); return np.maximum(np.abs(lo), np.abs(hi))

    @property
    def trajectory(self):
        lo, hi = self.bounds()
        return SimpleNamespace(position_extrema=[SimpleNamespace(min=a, max=b) for a,b in zip(lo,hi)])

    def suffix(self, elapsed):
        return replace(self, plan=self.plan.suffix(elapsed))


def schedule(plan, coordinates, phase):
    return PolynomialSchedule(plan, coordinates, HumanWaypointCandidate(
        'stage1e_joint_u', phase, coordinates.goal, coordinates.goal, np.zeros(2)))
