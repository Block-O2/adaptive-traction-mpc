from context_p2 import *
setup()
import numpy as np, hashlib, time, traceback
from traction_mpc_stage5.full3d_adaptive_integration_v1 import runtime as rt
read=lambda p:json.loads(p.read_text())
P2=P.parents[2]/'single_layer_force_mpc_v01_pilot2'
def gate():
    for n in ['outbound','return_hold','B']:assert read(P2/'zero'/f'{n}.json')['ok']
    assert read(P2/'zero/supervisor.json')['passed']
def params():
    c=read(MAIN/'stages/stage5_personalized_motion_learning/docs/adaptive_human_online_interface_v1/EXPERIMENT_CONTRACT.json')
    for n,d in [(c['cases'][0]['path'],c['cases'][0]['sha256']),(c['options_path'],c['options_sha256'])]:
        assert hashlib.sha256((MAIN/n).read_bytes()).hexdigest()==d
    return dict(qualification_case=c['cases'][0]['case'],qualification_arm='commissioning_only',simulate_planning_latency=True,formal_qualification=False,dev_a_recovery=True,dev_c_bumpless_transfer=False,dev_d_rigid_table_reference=True,autonomous_recovery_options=read(MAIN/c['options_path']),task_timeout_s=30.,runtime_capture={},execution_mode='SCIENTIFIC_SIMULATION',scientific_host_delay_s=0.)
if __name__=='__main__':
    gate()
    out=P/'B_runtime';out.mkdir(exist_ok=True)
    t=time.perf_counter()
    try:
        summary=rt.run_executed_case(out/'native',**params(),session_context={})
        result=dict(status=summary['status'],task=summary['task'],wall_s=time.perf_counter()-t)
    except Exception:result=dict(error=traceback.format_exc())
    (out/'run.json').write_text(json.dumps(rt._jsonable(result)))
    print(result.get('status'),result.get('error'))

