from initialize import R,src,old
import sys,os,ast,types,inspect,textwrap,json
sys.path.insert(0,str(src))
from baseline import *
from cases import registered
from score import score
from pathlib import Path
import numpy as np
d=Path(os.environ.get('P43_DATA',R))/'B'/(sys.argv[2] if len(sys.argv)>2 else sys.argv[1])
case=registered()[int(sys.argv[1])];opts=params();opts['qualification_case']=case['case']
dense=[]
def capture(loc):
    if os.getenv('P44_PIN'):
        os.sched_setaffinity(0,{2})
        sys.setswitchinterval(.001)
    plant=loc['runtime']['plant'];wall=loc['runtime']['wall_session']
    if os.getenv('P5_SERVICE'):
        from service5 import install
        install(wall)
    def sample():dense.append(np.r_[plant.data.time,plant._interface_value.human_wrench_world,plant.data.qpos[plant.human_qpos_indices],plant.data.qvel[plant.human_dof_indices],plant.data.qacc[plant.human_dof_indices],wall.active_receipt_index])
    if os.getenv("PILOT41_FAST"):
        from dense_probe import recorder
        sample,locate=recorder(plant,wall)
        globals()['dense_result']=locate
    sample();orig=plant.step_native
    def step():orig();sample()
    plant.step_native=step
    if len(sys.argv)>3 and sys.argv[3]=='profile':
        from profiling import install
        if os.getenv('P44_LEAN_TIMING'):
            from profiling import wrapped
            wall.prepare_apply=wrapped(wall.prepare_apply,'prepare_write')
        else:
            install(loc['runtime'])
tree=ast.parse(textwrap.dedent(inspect.getsource(rt._run_executed_case)))
extras={}
if os.getenv('P43_PROVIDER'):
    import bind43,reference43
    tree=bind43.bind(rt._run_executed_case,Path(os.environ['P43_DATA'])/'measurements'/sys.argv[2])
    from types import FunctionType
    from time_adapter import reference_transition, commit_return
    from time_resource_contract import finalization_reason
    host_commit = rt.attempt_return_commit
    host_commit = FunctionType(host_commit.__code__,
        {**host_commit.__globals__, 'return_finalization_reason': finalization_reason},
        host_commit.__name__, host_commit.__defaults__, host_commit.__closure__)
    host_commit.__kwdefaults__ = rt.attempt_return_commit.__kwdefaults__
    from frozen_commissioning import archived_handoff
    extras=dict(_fit_and_replay_commissioning=archived_handoff(case['sha256'],d/'identifier_off.json'),
                Provider=reference43.Provider, provider_events=reference43.events,
                reference_safe_task_transition=reference_transition, return_finalization_reason=finalization_reason,
                attempt_scientific_return_commit=commit_return, attempt_return_commit=host_commit)
class Tap(ast.NodeTransformer):
    def visit_For(self,node):
        if ast.unparse(node.iter)=='range(maximum_steps + 1)' and ast.unparse(node.target)=='step':return [ast.parse('capture(locals())').body[0],node]
        return self.generic_visit(node)
ns={**rt._run_executed_case.__globals__,'capture':capture,**extras}
exec(compile(ast.fix_missing_locations(Tap().visit(tree)),'<B-evaluation>','exec'),ns)
runner=types.FunctionType(rt.run_executed_case.__code__,{**rt.run_executed_case.__globals__,'_run_executed_case':ns['_run_executed_case']});runner.__kwdefaults__=rt.run_executed_case.__kwdefaults__
if __name__=='__main__':
    d.mkdir(parents=True,exist_ok=False)
    try:
        s=runner(d/'native',**opts,session_context={} if opts['execution_mode']=='SCIENTIFIC_SIMULATION' else None)
    finally:
        np.save(d/'dense.npy',globals().get('dense_result',lambda:dense)())
    print(score(d,case,'B')['status'])
    if len(sys.argv)>3 and sys.argv[3]=='profile':
        from profiling import report
        (d/'exclusive.json').write_text(json.dumps(report(),indent=1))
    sys.path.insert(0,str(old));from archive_raw import pack
    raw=d/'native/runtime_artifacts.json'
    if raw.is_file():pack(raw)
    elif not raw.with_suffix('.json.gz').is_file():raise FileNotFoundError(raw)
