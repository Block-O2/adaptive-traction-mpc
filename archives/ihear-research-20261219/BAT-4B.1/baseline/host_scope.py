"""Read code paths only. No host benchmark is run, no external process launched."""
from boot import *
import traction_mpc_stage5.cr12_plant as cr
from traction_mpc_stage3 import executable_command as ex
root=Path('/home/research/coding/adaptive-traction-mpc-side-studies/b_fast_jitter_m2_host_v1/code')
target=out/'reference';target.mkdir()
info=[]
def keep(p,f=None,why=None):
    if not p.is_file():return
    s=p.read_bytes()
    if f is None:f=p.name
    (target/f).write_bytes(s)
    info.append(dict(path=str(p),name=f,sha=hashlib.sha256(s).hexdigest(),why=why))
for p in root.glob('*.py'):
    text=p.read_text()
    if any(t in text for t in ('miss_rate','missed_grid','backlog_s','service_start_ns','fast_interval_s','native_step_limit','HOLD_minimum_s')):
        keep(p,why='host criteria')
for k,v in dict(source=cr.SensorBoundaryStage4Plant,executable=ex,guarantee=W if 'W' in globals() else rt._capture_boundary).items():
    p=Path(inspect.getsourcefile(v))
    keep(p,'runtime_'+k+'.py','source snapshots')
for fn in ('control_feedback_velocity_snapshot','robot_joint_control_velocity_snapshot'):
    (out/(fn+'.txt')).write_text(inspect.getsource(getattr(cr.SensorBoundaryStage4Plant,fn)))
table('dependencies.csv',info)
print(len(info),'files',len(list(root.glob('*.py'))),'host scripts')
