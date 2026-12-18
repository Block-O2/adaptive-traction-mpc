"""Pre-emission numerical evaluation repair, restricted to known constructors."""
import bootstrap
from fractions import Fraction as F
import numpy as np
from hermite_exact import quintic,evaluate
from traction_mpc_stage5 import human_waypoint_scheduler as native

def install():
    original=native.QuinticHumanWaypointSchedule.sample
    counts={'hermite':0,'constant':0,'unrecognized_original':0}
    def sample(self,elapsed_s):
        if not np.isfinite(elapsed_s) or elapsed_s<0:raise ValueError('invalid elapsed time')
        # HOLD has distinct constructor semantics. Never turn it into a move.
        if np.all(self.coefficients[:,1:]==0):
            counts['constant']+=1
            return native.ScheduledHumanReferenceSample(self.coefficients[:,0],np.zeros(2),np.zeros(2))
        expected=native._quintic_coefficients(self.start_q_rad,self.start_dq_rad_s,self.candidate.q_waypoint_rad,self.candidate.dq_waypoint_rad_s,self.duration_s)
        if not np.array_equal(expected,self.coefficients):
            counts['unrecognized_original']+=1
            return original(self,elapsed_s)
        counts['hermite']+=1;s=F(float(min(elapsed_s,self.duration_s)))/F(float(self.duration_s))
        co=[quintic(self.start_q_rad[j],self.start_dq_rad_s[j],0.,self.candidate.q_waypoint_rad[j],self.candidate.dq_waypoint_rad_s[j],0.,self.duration_s) for j in range(2)]
        return native.ScheduledHumanReferenceSample(*[np.array([float(evaluate(c,self.duration_s,s,d)) for c in co]) for d in range(3)])
    native.QuinticHumanWaypointSchedule.sample=sample
    return counts
