"""Stage1G finalization timing used by R1 RETURN."""
import math

def finalization_reason(*,physical_age,host_age,horizon_s,return_elapsed_s,phase_timeout_s,task_elapsed_s,task_timeout_s):
    args=(physical_age,host_age,horizon_s,return_elapsed_s,phase_timeout_s,task_elapsed_s,task_timeout_s)
    if not all(math.isfinite(v) for v in args):return 'INVALID_TERMINAL_RETURN_TIMING'
    if min(physical_age,host_age,return_elapsed_s,task_elapsed_s)<0:return 'INVALID_TERMINAL_RETURN_TIMING'
    if max(physical_age,host_age)>horizon_s+1e-12:return 'TERMINAL_RETURN_PROJECTION_HORIZON_EXCEEDED'
    if task_elapsed_s>task_timeout_s+1e-12:return 'RESOURCE_OVERRUN_STOP_NOT_PROVEN'
    return None
