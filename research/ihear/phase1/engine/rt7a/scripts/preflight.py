from metrics import *
import subprocess,platform,scipy,mujoco
L=B.parent/'BAT-4B.2-P1'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def listing(p):return {x.name:sha(x) for x in p.iterdir() if x.is_file()}
rows=read(L/'tables/inputs.csv')
for x in rows:
    typ,rel=x['member'].split('/',1)
    src={'workspace':B.parent,'linux':Path('/'),'final':L/'final','providers':B/'providers'}[typ]/rel
    assert sha(src)==x['expected'],src
assert len(rows)==353
for name in ['spin','providers']:assert listing(B/name)==listing(L/name)
assert sha(B/'scripts/observe.py')==sha(L/'scripts/observe.py')
env=dict(python=sys.version,python_path=sys.executable,interpreter=str(Path(sys.executable).resolve()),
        platform=platform.platform(),machine=platform.machine(),mujoco=mujoco.__version__,mujoco_root=str(mujoco.__file__),
        numpy=np.__version__,scipy=scipy.__version__,gxx=subprocess.check_output(['g++','--version'],text=True).splitlines()[0])
assert env==obj(L/'env','runtime.json'),env
def git(*args):return subprocess.check_output(['git','-C','core',*args],text=True)
r=dict(env=env,inputs=len(rows),spin=listing(B/'spin'),reference=sha(L/'tables/inputs.csv'),git_linux=git('rev-parse','HEAD').strip(),local="Unversioned desktop project",history=sha(B.parent/'RESEARCH_HISTORY.md'),cleanup=sha(B.parent/'CLEANUP_REPORT_ZH.md'),original_scorer=sha(B.parent/'BAT-4B.1/tools/evaluate.py'),contract=obj(L/'results','design.json'),start=time.time())
with (B/'results/preflight.json').open('x') as f:json.dump(r,f,indent=2)
print('matched inputs',len(rows),env)

