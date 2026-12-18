"""Active dependency inventory. Cold imports only. No physics or controller loops."""
from shared_edge import *
import importlib
def save():
 q={'capture':W.capture,'boundary':rt._capture_boundary,'step':W._step,'monitor_update':rt.SplitAccelerationMonitorV1.update,
    'measure':rt.CausalMeasurementLayer,'upper_entry':upper.entry,'polynomial_entry':upper.stationary,
    'fast_eval':rt._execute_interval,'task_trial':rt._run_executed_case,'current_guard':P.ScientificGuard,'model_identity':lab.model_key}
 for name,f in q.items():
    (out/(name+'.txt')).write_text(inspect.getsource(f))
 deps=[]
 for key,mod in sorted(sys.modules.items()):
    path=getattr(mod,'__file__',None)
    if not path:continue
    p=Path(path).resolve()
    if p.is_file() and ('/coding/' in str(p).lower() or 'adaptive_traction' in str(p)):
        deps.append(dict(module=key,path=str(p),bytes=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
 table('used.csv',deps)
if __name__=='__main__':save()
