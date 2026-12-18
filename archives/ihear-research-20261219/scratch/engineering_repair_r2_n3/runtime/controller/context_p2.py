"""Use the frozen D executor with the primary checkout's native modules."""
import os, sys, json
from pathlib import Path
P=Path(__file__).resolve().parent
WIN=os.name=='nt'
DIST=Path('//wsl.localhost/Ubuntu-Research-Verify') if WIN else Path('/')
ROOT=DIST/'home/research/coding'
MAIN=ROOT/'adaptive-traction-mpc-fgdw'
LEARN=ROOT/'adaptive-traction-mpc-learning'
ST=LEARN/'research/local_studies'
G=ST/'ihear_lab_stage1g_v1'
P1=P.parents[2]/'single_layer_force_mpc_v01_pilot1'
SRC=P/'source'
if WIN: sys.path.insert(0,str(P/'win_deps'))
def resolve_path(s):
    if s.startswith('/mnt/c/') and WIN:return Path('C:/'+s[7:])
    return DIST/s.lstrip('/') if s.startswith('/') else Path(s)
def setup():
    import importlib.util
    # Historical extensions import bootstrap, whose module globals also
    # locate the frozen contract. Keep exact algorithms in their real files.
    import types
    boot=types.ModuleType('bootstrap')
    boot.P=G
    boot.R=MAIN
    sys.modules['bootstrap']=boot
    sys.path[:0]=[str(SRC),*[str(MAIN/'stages'/s/'src') for s in ('stage3_full3d','stage4_adaptive_control','stage5_personalized_motion_learning')],str(G),*[str(ST/f'ihear_lab_stage1{s}_v1') for s in ('e','d','f')],str(ST/'ihear_lab_stage1b_v1/deps'),str(P1)]
    SRC.mkdir(exist_ok=True)
    # Isolate platform path translation. Never change model data.
    path=ST/'ihear_lab_stage1e_v1/fixtures.py'
    source=path.read_text(encoding='utf8')
    if WIN:source=source.replace("Path('/home/research/coding/","Path('//wsl.localhost/Ubuntu-Research-Verify/home/research/coding/")
    target=SRC/'fixtures.py'
    if not target.exists() or target.read_text(encoding='utf8')!=source:
        staging=SRC/f'fixtures.{os.getpid()}.tmp'
        staging.write_text(source,encoding='utf8')
        staging.replace(target)


