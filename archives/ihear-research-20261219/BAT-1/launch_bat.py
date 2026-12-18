"""One registered case, one process, Scientific only. No Engineering provider."""
import hashlib, json, os, platform, runpy, sys
from pathlib import Path
from importlib.metadata import version
ROOT=Path(__file__).resolve().parent
R=ROOT.parent/'scratch/engineering_repair_r2_n3'
E=Path(os.environ['P43_DATA']).resolve()
assert E.is_relative_to(ROOT) and ROOT==Path.cwd()
mode=sys.argv[1]
assert mode in ('A','B') and sys.flags.optimize==0
if mode=='B':
    gate=json.loads((E/'runs/A/verification.json').read_text())
    if gate['decision']!='PASS': raise SystemExit('BAT-1A did not pass')
sys.path[:0]=[str(R/'runtime/controller'),str(R/'runtime')]
import baseline
import drive
sys.modules['light_drive']=drive
drive.MODE=mode
sys.argv=[str(R/'verify_identifier_smoke.py'),mode,'P','--case','0','--native','--fast','--candidate42']
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
try:
    runpy.run_path(sys.argv[0],run_name='__main__')
finally:
    files={Path(m.__file__).resolve() for m in list(sys.modules.values()) if getattr(m,'__file__',None)}
    files={p for p in files if p.is_file() and (str(p).startswith('/home/research/coding/') or p.is_relative_to(ROOT.parent))}
    for folder in (ROOT,R,R/'runtime',R/'runtime/controller',R/'runtime/controller/source',ROOT.parent/'BAT-0',ROOT.parent/'MF-0'):
        files.update(folder.glob('*.py'))
    files.update([ROOT/'run.sh',ROOT.parent/'BAT-0/SHA256SUMS',ROOT.parent/'scratch/engineering_repair_r2_a5/runtime/robot_stop.py',
                  ROOT.parent/'scratch/engineering_repair_r2_a5/runtime/controller/force.py'])
    m=dict(python=sys.version,exe=sys.executable,platform=platform.platform(),packages={k:version(k) for k in ('numpy','scipy','pandas','matplotlib','mujoco')},
           affinity=sorted(os.sched_getaffinity(0)),sha256={str(p):sha(p) for p in sorted(files)})
    if E.exists(): (E/f'versions_{mode}.json').write_text(json.dumps(m,indent=1))
