from context_p2 import *
setup()
from exact_cache import install as install_cache
install_cache()
import numpy as np,traceback
sys.argv=[__file__,str(P/'zero')]
from zero_fixture import fixture
from fixtures import native_context
from reference import build,qualified
from traction_mpc_stage4.mpc import NO_SAFE_ACTION
from traction_mpc_stage5.full3d_adaptive_integration_v1 import runtime as rt
r,life,wall,tx,request,inc,kw=fixture('supervisor_brake')
proof={}
try:
    s=build(inc.sample(0.),np.array([1.,1.5]),inc,native_context()[-1])
    kw['coverage']=qualified(s,tx.scheduler,tx.belief,np.zeros(2),0.,kw['epoch'],proof)
    cmd=r['supervisor'].command
    def fault(*a,**kw):
        kw['mpc_status']=NO_SAFE_ACTION
        return cmd(*a,**kw)
    r['supervisor'].command=fault
    try:tx.activate(request,s,**kw)
    except (ValueError,RuntimeError) as e:proof['error']=str(e)
    proof.update(revoked=tx.revoked,proposed_owner=tx.owner.schedule is s,steps=wall.steps,receipt=wall.applied_commands[-1],request=life.records()[request.request_id])
    proof['passed']=bool(proof['error'] and tx.revoked and tx.owner.schedule is not s and wall.steps==0 and wall.applied_commands[-1]['supervisor_mode']=='BRAKE')
finally:
    wall.active=False;wall.release_runtime_maintenance();life.close('ZERO_BRAKE')
    (P/'zero/supervisor.json').write_text(json.dumps(rt._jsonable(proof)))
print(proof.get('passed'),proof.get('error'))

