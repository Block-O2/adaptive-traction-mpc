"""Native B comparator with evaluation-only sampling after exactly the same registered handoff."""
from baseline import *
import inspect,types,ast,textwrap
if __name__=='__main__':
    out=P/'B_dense'
    out.mkdir(exist_ok=False)
    dense=[]
    def monitor(loc):
        plant=loc['runtime']['plant'];wall=loc['runtime']['wall_session']
        def sample():
            dense.append(np.r_[plant.data.time,plant._interface_value.human_wrench_world.copy(),plant.data.qpos[plant.human_qpos_indices],plant.data.qvel[plant.human_dof_indices],plant.data.qacc[plant.human_dof_indices],wall.active_receipt_index])
        sample()
        original=plant.step_native
        def observed():
            original();sample()
        plant.step_native=observed
    tree=ast.parse(textwrap.dedent(inspect.getsource(rt._run_executed_case)))
    hits=[]
    class Before(ast.NodeTransformer):
        def visit_For(self,node):
            if ast.unparse(node.iter)=='range(maximum_steps + 1)' and ast.unparse(node.target)=='step':
                hits.append(node.lineno);return [ast.parse('monitor(locals())').body[0],node]
            return self.generic_visit(node)
    tree=Before().visit(tree);assert len(hits)==1
    ns={**rt._run_executed_case.__globals__,'monitor':monitor}
    exec(compile(ast.fix_missing_locations(tree),'<B_dense>','exec'),ns)
    runner=types.FunctionType(rt.run_executed_case.__code__,{**rt.run_executed_case.__globals__,'_run_executed_case':ns['_run_executed_case']})
    runner.__kwdefaults__=rt.run_executed_case.__kwdefaults__
    result=runner(out/'native',**params(),session_context={})
    np.save(out/'dense.npy',np.asarray(dense))
    with np.load(P/'B_runtime/native/trace.npz') as a,np.load(out/'native/trace.npz') as b:
        assert set(a.files)==set(b.files)
        for k in a.files:
            assert (np.array_equal(a[k],b[k],equal_nan=True) if a[k].dtype.kind in 'fc' else np.array_equal(a[k],b[k])),k
        idx=a['stage']=='TASK';qt=a['evaluation_only_human_state_rad_rad_s'][idx,:2];ref=a['reference_q_rad'][idx]
    d=np.asarray(dense);length=d[-1,0]-d[0,0];assert abs(length-16)<1e-8
    f=d[:,1:4];m=np.linalg.norm(d[:,4:7],axis=1);v,a=np.rad2deg(d[:,9:11]),np.rad2deg(d[:,11:13]);rate=np.linalg.norm(np.diff(f,axis=0),axis=1)/.00025
    n=np.linalg.norm(f,axis=1)
    rms=lambda v:np.sqrt(np.mean(v*v,axis=0))
    metrics=dict(status=result['status'],dense_nodes=len(d),all_trace_fields_identical=True,time=length,mean=np.trapezoid(n)/(len(n)-1),impulse=np.trapezoid(n)*.00025,peak=n.max(),moment=[np.trapezoid(m)/(len(m)-1),m.max()],rate=[rms(rate),np.quantile(rate,.95),rate.max()],velocity=rms(v),acc=rms(a),jerk=rms(np.diff(a,axis=0)/.00025),track=rms(np.rad2deg(qt-ref)))
    (out/'evaluation.json').write_text(json.dumps(rt._jsonable(metrics),indent=2))
    print(metrics)
