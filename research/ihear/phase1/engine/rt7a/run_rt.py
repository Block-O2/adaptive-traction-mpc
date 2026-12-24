"""Serial launcher. Only isolated simulated actuators. No overwrite and no hidden retries."""
import os,sys,json,time,shutil,subprocess,hashlib,re
from pathlib import Path
base=Path(__file__).resolve().parent
label,tag,mode,case,fault=sys.argv[1:]
assert label in ('D2','B2') and re.fullmatch('[a-zA-Z0-9_]+',tag)
assert mode in ('diagnostic','science','enforce')
os.chdir(base if label=='D2' else base.parent/'iHEAR-RT-AB-B2')
from series import study,perturb
from matrix import dump,read,digest
p=study()
j=p['jobs'][case]
assert not j['history'] and j['tap']=='on' and not j['push_N']
r=Path('runs',label,tag).resolve()
r.mkdir(parents=True,exist_ok=False)
assert shutil.disk_usage('.').free>5*10**9
dump(r/'job.json',j)
dump(r/'anatomy.json',p['bodies'][j['person']])
dump(r/'measurement.json',{k:v for k,v in j.items() if k.startswith(('seed','noise','bias'))})
for cpp in Path('edge').glob('*.cpp'):shutil.copyfile(cpp,r/cpp.name)
perturb(r,j)
frozen=read(base/('frozen_'+label+'.json'))
files={s:digest(s) for s in frozen}
for x in list(Path('.').glob('rt_*.py'))+list(Path('edge').glob('rt_*.py')):files[str(x)]=digest(x)
changes={k:v for k,v in files.items() if frozen.get(k)!=v}
env=dict(os.environ,C1_PERSON=j['person'],C1_SCALE=str(j['scale']),C1_ARM='split',C1_SHADOW=j['tap'],CPU_PAIR=os.environ['CPU_PAIR'],
 PHYS_CPU=os.environ['PHYS_CPU'],SHADOW_CPU=os.environ['SHADOW_CPU'],CL_RUN=str(r),CD_MODE=('dry' if fault=='dry' else 'write') if label=='D2' else 'fixed',
 CD_FAULT=fault,RT_SIM=mode)
env.pop('C1_EARLY_MOTION',None)
args=['bash','lab.sh','scripts/observe.py',sys.executable,'-B','-u','edge/localpin.py','edge/controller.py',
      '20','3000','9','10',mode]+(['mirror','oracle'] if mode=='science' else [])+['cpu='+env['CPU_PAIR']+','+env['PHYS_CPU']]
if fault=='probe':args[args.index('edge/controller.py')]='edge/rt_probe.py'
meta=dict(tag=tag,mode=mode,case=case,fault=fault,label=label,argv=args,changes=changes,boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
    source=digest(base/('frozen_'+label+'.json')),lane=digest(r/'lane.cpp'),start=time.time())
dump(r/'run.json',meta)
with (r/'log').open('w') as f:
    rc=subprocess.run(args,env=env,stdout=f,stderr=subprocess.STDOUT).returncode
(r/'exit').write_text(str(rc))
if rc:print((r/'log').read_text()[-2000:])
if (r/'shutdown.json').exists():
    z=read(r/'shutdown.json')
    print(tag,case,mode,rc,z['step'],z['status'],(z['first'] or {}).get('message'),z['secondary'],round(time.time()-meta['start'],2))
elif rc==0:raise RuntimeError('missing shutdown')
sys.exit(rc)
