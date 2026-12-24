"""Independent t=0 verification, including patients denied before D creates a session."""
from matrix import locked,Path,read,source,digest,csvsave
import os,csv,json
P=locked()
root=Path('records/initial')
root.mkdir(exist_ok=True)
os.environ['CL_RUN']=str(root.resolve())
import fixture_c1 as fixture
from native_lane import build_watch, NativeWatch
import numpy as np
import shutil
shutil.copyfile('edge/native_watch.cpp',root/'native_watch.cpp')
func=build_watch()
rows=[]
for tag,j in P['jobs'].items():
    if j['group'] not in ('main','new') and tag not in ('under','over'):continue
    d=Path('runs','A')/tag
    os.environ['CL_RUN']=str(d.resolve())
    p,c=fixture.instantiate(j['person'],j['scale'])
    assert read(d/'assembly.json')==read(root/'assembly.json') and read(d/'evaluation.json')==read(root/'evaluation.json')
    guard=fixture.physical_guard(p,c)
    chk=NativeWatch(guard,func,1,True)
    try:
        chk.check()
        status='PASS'
    except RuntimeError as error:
        if not guard.failure:raise
        status=str(error)
    a=np.array(guard.native[0])
    info=dict(run=tag,status=status,ncon=p.data.ncon,max_residual_Nm=max(abs(np.array(read(root/'assembly.json')['residual']))),
        a_hip=a[29],a_knee=a[30],F=np.linalg.norm(a[31:34]),M=np.linalg.norm(a[34:37]),**dict(zip(guard.parts,1000*a[2:7])))
    rows.append(info)
csvsave('tables/assembly.csv',rows)
print('Assembly cross-check',len(rows),[r for r in rows if r['status']!='PASS'])
# Recheck upstream manifest, actual native binary and the paths relative to P1.
def upstream():return read('lock.json')['sources']
assert all(digest(f)==h for f,h in upstream().items())
d=Path('../BAT-4B.4-D')
p=Path('../BAT-4B.2-P1')
m=read(d/'baseline/manifest.json')
paths={'linux':Path('/'),'final':p/'final','providers':p/'providers','workspace':Path('..')}
checks=[]
def check(group,file,h):
    actual=digest(file) if file.exists() else None
    checks.append(dict(group=group,file=file.as_posix(),expected=h,actual=actual,ok=actual==h))
check('manifest',d/'baseline/manifest.json','e0d5c4b2207f0012c52fe2b41586f22962cc82b2a639f5c9186469ae9f762aab')
check('binary',d/m['so'],m['binary'])
check('index',d/'baseline/inputs.csv',digest(p/'tables/inputs.csv'))
for f,h in m['files'].items():check('D',d/f,h)
for f,h in m['validation_inputs'].items():check('validation',Path('..')/f,h)
for r in csv.DictReader((d/'baseline/inputs.csv').open(encoding='utf-8-sig')):
    cat,name=r['member'].split('/',1)
    check('D-input',paths[cat]/name,r['expected'])
for f,h in upstream().items():check('upstream',Path(f),h)
csvsave('tables/integrity.csv',checks)
print('Freeze checks',len(checks),[r for r in checks if not r['ok']][:10])
assert all(r['ok'] for r in checks)
