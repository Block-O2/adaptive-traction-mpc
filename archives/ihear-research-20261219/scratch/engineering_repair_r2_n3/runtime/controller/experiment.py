from baseline import *
import ast,inspect,textwrap,types,sys
from time import perf_counter
import driver_frozen as driver
from original_exact_sampler import install
from control import Policy
import argparse
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('tag')
    parser.add_argument('arm',choices=['W','C2','C3','M0'])
    parser.add_argument('--case',type=int,default=0)
    parser.add_argument('--weights',nargs=3,type=float,default=[.01,.01,.15])
    parser.add_argument('--ticks',type=int)
    parser.add_argument('--adaptive-endpoint',action='store_true')
    args=parser.parse_args()
    out=P/'runs'/args.tag
    out.mkdir(parents=True,exist_ok=False)
    def dump(n,x):(out/n).write_text(json.dumps(rt._jsonable(x),allow_nan=False))
    gate()
    assert read(P2/'gateB.json')['passed'] and read(P2/'B_runtime/comparison.json')['passed']
    assert (P.parent/'identity.json').exists()
    from exact_cache import install as install_exact_cache
    install_exact_cache()
    install()
    contract=read(MAIN/'stages/stage5_personalized_motion_learning/docs/adaptive_human_online_interface_v1/EXPERIMENT_CONTRACT.json')
    sys.path.insert(0,str(P.parent))
    from cases import registered
    case=registered()[args.case]
    assert hashlib.sha256((MAIN/case['path']).read_bytes()).hexdigest()==case['sha256']
    params_live=params();params_live['qualification_case']=case['case']
    frozen=ST/'ihear_lab_stage1h_v1/runs/D_frozen/D_DECISIONS.json'
    raw=read(frozen)
    seeds={ph:next(d for d in raw if d['phase']==ph) for ph in ('OUTBOUND','RETURN')}
    policy=Policy(args.arm,args.weights,seeds,args.adaptive_endpoint)
    dump('setup.json',dict(args=vars(args),case=case['id'],casehash=case['sha256'],seeds={k:{n:v.get(n) for n in ['selected','feasible_seed_repair','terminal_endpoint_family']} for k,v in seeds.items()},sources={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in [P/'control.py',P/'reference.py',P/'driver_frozen.py',P/'experiment.py']}))
    src=inspect.getsource(driver.run)
    def change(old,new,n):
        global src
        assert src.count(old)==n,old
        src=src.replace(old,new)
    change('lambda:optimize(initial=',"lambda:optimize(x=x,observed=(state[:2],state[2:],split.human_motion_acceleration_rad_s2),wrench=np.r_[interface.measured_force_world_n,interface.measured_moment_world_nm],initial=",2)
    change('next_decision=now+.100','next_decision=now+.040',2)
    # Leave an installed recovery owner untouched; per-tick revalidation remains active.
    change('if not terminal and now>=next_decision-1e-10:',"if not terminal and now>=next_decision-1e-10 and (phase_changed or not optimize.latch):",1)
    if args.arm=='W':
        change('and (phase_changed or not optimize.latch):','and (phase_changed or owner.schedule is None):',1)
    if args.ticks:
        needle="if hard:status='SAFETY_FAILURE';reason=hard;break"
        change(needle,needle+"\n            if len(trace)>"+str(args.ticks)+":status='DIAGNOSTIC_BOUNDARY';break",1)
    ns={**driver.run.__globals__,'optimize':policy}
    exec(compile(src,'<Pilot3-live>','exec'),ns)
    dense=[]
    def handoff(loc):
        runtime=loc['runtime'];plant=runtime['plant'];wall=runtime['wall_session']
        dump('belief.json',loc['updater'].snapshot().value_state_record())
        def sample():
            dense.append(np.r_[plant.data.time,plant._interface_value.human_wrench_world.copy(),
                        plant.data.qpos[plant.human_qpos_indices],plant.data.qvel[plant.human_dof_indices],
                        plant.data.qacc[plant.human_dof_indices],wall.active_receipt_index])
        sample()
        original=plant.step_native
        def capture():
            original();sample()
        plant.step_native=capture
        try:return ns['run'](loc,out)
        finally:
            trace_file=out/'D_TRACE.json'
            if trace_file.exists():
                task_rows=read(trace_file)
                torque=[np.max(np.abs(t['applied_torque_nm'])/plant.torque_limits_nm) for t in task_rows if t.get('applied_torque_nm') is not None]
                requests=runtime['plan_lifecycle'].records()
                if isinstance(requests,dict):requests=list(requests.values())
                dump('native_metrics.json',dict(true_physics=runtime['true_physics_monitor'].record(),torque_fraction=max(torque,default=None),requests=requests))
            np.save(out/'dense.npy',np.asarray(dense))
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
    ns2={**rt._run_executed_case.__globals__,'handoff':handoff}
    exec(compile(ast.fix_missing_locations(tree),'<Pilot3-commissioning>','exec'),ns2)
    runner=types.FunctionType(rt.run_executed_case.__code__,{**rt.run_executed_case.__globals__,'_run_executed_case':ns2['_run_executed_case']})
    runner.__kwdefaults__=rt.run_executed_case.__kwdefaults__
    try:result=runner(out/'native',**params_live)
    except Exception:result=dict(status='EXCEPTION',reason=traceback.format_exc())
    dump('run.json',result)
    print(out.name,result.get('status'),result.get('reason'),flush=True)
