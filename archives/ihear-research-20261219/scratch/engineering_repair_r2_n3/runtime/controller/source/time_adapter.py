"""Isolated normal-phase deadline policy; actual elapsed is never rewritten."""
import bootstrap
import ast,inspect,textwrap,types
from dataclasses import replace
from traction_mpc_stage5.task import TaskPhase
from traction_mpc_stage5.human_waypoint_scheduler import QuinticHumanWaypointSchedulerV1

def adapt(method):
    tree=ast.parse(textwrap.dedent(inspect.getsource(method)));changed=[]
    class T(ast.NodeTransformer):
        def visit_If(self,node):
            self.generic_visit(node)
            if any(isinstance(x,ast.Attribute) and x.attr=='phase_timeout_s' for x in ast.walk(node.test)):
                changed.append(ast.unparse(node.test))
                phase=ast.parse('candidate.phase not in (TaskPhase.OUTBOUND,TaskPhase.RETURN)',mode='eval').body
                node.test=ast.BoolOp(op=ast.And(),values=[phase,node.test])
            return node
    tree=T().visit(tree);ast.fix_missing_locations(tree)
    expected={'_validate_request':['phase_elapsed_s >= self.spec.phase_timeout_s'],
              'plan_fixed_duration_reference_contract':['phase_elapsed_s + duration_s > self.spec.phase_timeout_s + 1e-12']}
    if changed!=expected[method.__name__]:raise RuntimeError('UPSTREAM_TIME_GUARD_CHANGED:'+repr(changed))
    ns=dict(method.__globals__);exec(compile(tree,'<stage1g_time_adapter>','exec'),ns)
    return ns[method.__name__],changed

class NewScheduler(QuinticHumanWaypointSchedulerV1):
    _validate_request,request_changes=adapt(QuinticHumanWaypointSchedulerV1._validate_request)
    plan_fixed_duration_reference_contract,fixed_changes=adapt(QuinticHumanWaypointSchedulerV1.plan_fixed_duration_reference_contract)

def from_scheduler(old):
    # All instance configuration and limits are shared, not replaced.
    new=NewScheduler.__new__(NewScheduler);new.__dict__.update(old.__dict__);return new

# The projected-arrival branch has its own direct timeout call in addition to
# transition_phase. Both are adapted, while HOLD keeps the original timeout.
from traction_mpc_stage5 import task

def new_phase_timed_out(spec,state):
    if state.phase in (task.TaskPhase.OUTBOUND,task.TaskPhase.RETURN):return False
    return task.phase_timed_out(spec,state)

# A separate function with the exact native task body and one explicit policy
# dependency. Native task globals/spec/elapsed clocks remain untouched.
transition_new=types.FunctionType(task.transition_phase.__code__,
    {**task.transition_phase.__globals__,'phase_timed_out':new_phase_timed_out},'transition_new')
transition_new.__defaults__=task.transition_phase.__defaults__
transition_new.__kwdefaults__=task.transition_phase.__kwdefaults__

from traction_mpc_stage5.full3d_adaptive_integration_v1.activation_validation import SensorSupportedTaskClock
class NewTaskClock(SensorSupportedTaskClock):pass
NewTaskClock.transition=types.FunctionType(SensorSupportedTaskClock.transition.__code__,
    {**SensorSupportedTaskClock.transition.__globals__,'transition_phase':transition_new,'phase_timed_out':new_phase_timed_out},'transition')
NewTaskClock.transition.__defaults__=SensorSupportedTaskClock.transition.__defaults__
NewTaskClock.transition.__kwdefaults__=SensorSupportedTaskClock.transition.__kwdefaults__

from traction_mpc_stage5.full3d_adaptive_integration_v1.activation_validation import reference_safe_task_transition as original_reference_transition
reference_transition=types.FunctionType(original_reference_transition.__code__,
    {**original_reference_transition.__globals__,'phase_timed_out':new_phase_timed_out},'stage1g_reference_transition')
reference_transition.__defaults__=original_reference_transition.__defaults__
reference_transition.__kwdefaults__=original_reference_transition.__kwdefaults__

def stopping_task_state(spec,state,physical_dt):
    from traction_mpc_stage5.task import phase_timed_out,abort_episode
    updated=replace(state,phase_elapsed_s=state.phase_elapsed_s+physical_dt)
    # Stop execution suspends normal handoff/dwell credit, not the original
    # HOLD protection or the actual phase clock.
    if state.phase is TaskPhase.HOLD and phase_timed_out(spec,updated):return abort_episode(updated,'TIMEOUT_HOLD')
    return updated

from traction_mpc_stage5.full3d_adaptive_integration_v1.terminal_commit import attempt_scientific_return_commit
from time_resource_contract import finalization_reason
commit_return=types.FunctionType(attempt_scientific_return_commit.__code__,
    {**attempt_scientific_return_commit.__globals__,'return_finalization_reason':finalization_reason},'stage1g_commit_return')
commit_return.__kwdefaults__=attempt_scientific_return_commit.__kwdefaults__
