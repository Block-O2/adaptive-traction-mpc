from baseline import *
import ast,inspect,textwrap,types,sys
from time import perf_counter
from original_exact_sampler import install
from physical_candidate import PhysicalPolicy
import light_drive
from profiling import report
import argparse
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('tag')
    parser.add_argument('arm',choices=['C2','C3'])
    parser.add_argument('--case',type=int,default=0)
    parser.set_defaults(weights=[.01,.02,.15])
    parser.add_argument('--ticks',type=int)
    parser.add_argument('--adaptive-endpoint',action='store_true')
    parser.add_argument('--stop',type=float)
    parser.add_argument('--miss-at',type=float)
    parser.add_argument('--on',action='store_true')
    parser.add_argument('--async-owner',action='store_true')
    parser.add_argument('--host',action='store_true')
    parser.add_argument('--epoch-profile',choices=['original','cached'])
    args=parser.parse_args()
    if args.on: parser.error('R1 requires Human Identifier OFF')
    out=Path(os.environ['P43_DATA'])/'runs'/args.tag
    out.mkdir(parents=True,exist_ok=False)
    def dump(n,x):(out/n).write_text(json.dumps(rt._jsonable(x),allow_nan=False))
    gate()
    assert read(P2/'gateB.json')['passed'] and read(P2/'B_runtime/comparison.json')['passed']
    assert (P.parents[2]/'single_layer_force_mpc_v01_pilot4/identity.json').exists()
    from exact_cache import install as install_exact_cache
    install_exact_cache()
    install()
    contract=read(MAIN/'stages/stage5_personalized_motion_learning/docs/adaptive_human_online_interface_v1/EXPERIMENT_CONTRACT.json')
    sys.path.insert(0,str(P.parent))
    from cases import registered
    case=registered()[args.case]
    assert hashlib.sha256((MAIN/case['path']).read_bytes()).hexdigest()==case['sha256']
    params_live=params();params_live['qualification_case']=case['case']
    params_live['qualification_arm']='commissioning_only'
    if args.host:params_live['execution_mode']='REALTIME_CHARACTERIZATION'
    policy=PhysicalPolicy(args.arm)
    dump('setup.json',dict(args=vars(args),case=case['id'],casehash=case['sha256'],modules={m.__name__:m.__file__ for m in (rt,light_drive,sys.modules['light_packet'],sys.modules['force'])},sha256={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in P.glob('light*.py')}))
    dense=[]
    def handoff(loc):
        runtime=loc['runtime'];plant=runtime['plant'];wall=runtime['wall_session']
        runtime['p42_handoff_entry_ns']=__import__('time').monotonic_ns()
        belief_record=loc['updater'].snapshot().value_state_record()
        def sample():
            dense.append(np.r_[plant.data.time,plant._interface_value.human_wrench_world.copy(),
                        plant.data.qpos[plant.human_qpos_indices],plant.data.qvel[plant.human_dof_indices],
                        plant.data.qacc[plant.human_dof_indices],wall.active_receipt_index])
        dense_result=lambda:np.asarray(dense)
        if os.getenv("PILOT41_FAST"):
            from dense_probe import recorder
            sample,dense_result=recorder(plant,wall)
        sample()
        original=plant.step_native
        def capture():
            original();sample()
        plant.step_native=capture
        audit=None
        if args.epoch_profile:
            from epoch_profile import install as profile_epoch
            audit=profile_epoch(loc,out,args.epoch_profile=='cached')
        try:return light_drive.run(loc,out,policy,args)
        finally:
            dump('belief.json',belief_record)
            if audit:audit()
            trace_file=out/'D_TRACE.json'
            if trace_file.exists():
                task_rows=read(trace_file)
                torque=[np.max(np.abs(t['applied_torque_nm'])/plant.torque_limits_nm) for t in task_rows if t.get('applied_torque_nm') is not None]
                requests=runtime['plan_lifecycle'].records()
                if isinstance(requests,dict):requests=list(requests.values())
                dump('native_metrics.json',dict(true_physics=runtime['true_physics_monitor'].record(),torque_fraction=max(torque,default=None),requests=requests))
            np.save(out/'dense.npy',dense_result())
            dump('plans.json',policy.record)
            dump('return_guard.json',runtime.get('return_projection_finalization'))
    tree=ast.parse(textwrap.dedent(inspect.getsource(rt._run_executed_case)))
    hits=[]
    class Switch(ast.NodeTransformer):
        def visit_For(self,node):
            if ast.unparse(node.iter)=='range(maximum_steps + 1)' and ast.unparse(node.target)=='step':
                hits.append(node.lineno);return ast.parse('return handoff(locals())').body[0]
            return self.generic_visit(node)
    tree=Switch().visit(tree);assert len(hits)==1
    from frozen_commissioning import archived_handoff
    ns2={**rt._run_executed_case.__globals__,'handoff':handoff,
         '_fit_and_replay_commissioning':archived_handoff(case['sha256'],out/'identifier_off.json')}
    exec(compile(ast.fix_missing_locations(tree),'<Pilot3-commissioning>','exec'),ns2)
    runner=types.FunctionType(rt.run_executed_case.__code__,{**rt.run_executed_case.__globals__,'_run_executed_case':ns2['_run_executed_case']})
    runner.__kwdefaults__=rt.run_executed_case.__kwdefaults__
    try:result=runner(out/'native',**params_live)
    except Exception:result=dict(status='EXCEPTION',reason=traceback.format_exc())
    dump('run.json',result)
    from score import score
    from pathlib import Path
    if result.get('status')=='COMPLETE' and (out/'D_RESULT.json').exists():
        try:score(out,case)
        except Exception:dump('score_error.json',traceback.format_exc())
    print(out.name,result.get('status'),result.get('reason'),flush=True)
    from archive_new import archive
    archive(out)
