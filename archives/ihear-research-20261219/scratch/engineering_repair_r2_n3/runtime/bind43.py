"""Replace only the TASK planning/selection block in the loaded B function."""
import ast
import inspect
import textwrap
from pathlib import Path
import reference43

def bind(fn, evidence):
    source=textwrap.dedent(inspect.getsource(fn))
    marker='    for step in range(maximum_steps + 1):'
    assert source.count(marker)==1
    source=source.replace(marker,'    provider = Provider(locals())\n'+marker)
    pre,inside=source.split(marker)
    a=inside.index('        truth, measurement = _capture_boundary(runtime)')
    z=inside.index('        split = runtime["monitor"].update(',a)
    head=inside[a:z]
    head=head.replace('runtime["model"] = belief.human_model()', 'runtime["model"] = provider.model if belief.sequence == provider.b.sequence else belief.human_model()')
    head=head.replace('observation, interface = observer.update(', 'observation, interface = provider.observe_current(').replace('human_model_version=f"belief_{belief.sequence}"','version=f"belief_{belief.sequence}"')
    if __import__('os').getenv('P44_OFF_CACHE'):
        torque='        torque = measured_transmitted_human_input(observation, interface, runtime["model"])'
        marker_current='            current = {"time_s"'
        assert head.count(torque)==1 and head.count(marker_current)==1
        head=head.replace(torque+'\n','').replace(marker_current,'    '+torque+'\n'+marker_current)
    source=pre+marker+inside[:a]+head+inside[z:]
    complete='(reference_governor.is_complete(active_schedule) if reference_governor is not None else (float(plant.data.time) if runtime.get("wall_session") is not None else float(truth.time_s)) - schedule_start_time + 1.0e-12 >= active_schedule.duration_s)'
    assert source.count(complete)==3
    source=source.replace(complete,'provider.ready(float(plant.data.time))')
    source=source.replace('endpoint = active_schedule.sample(active_schedule.duration_s)','endpoint = provider.sample(float(plant.data.time))')
    start=source.index('        if (fallback_latch is not None and fallback_latch.mode == "BRAKING"')
    end=source.index('        reference_state = np.concatenate([reference.q_rad',start)
    source=source[:start]+'''        try:
            reference, active_schedule = provider.tick(locals())
        except (RuntimeError, ValueError) as err:
            provider_events.append(dict(event='rejection', time=float(plant.data.time), reason=repr(err)))
            task_state = abort_episode(task_state, str(err))
            continue
'''+source[end:]
    evidence.joinpath('bound_runtime.py').write_text(source)
    return ast.parse(source)

