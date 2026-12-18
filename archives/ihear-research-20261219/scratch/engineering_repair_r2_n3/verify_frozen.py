"""Read-only identity check against the R0 archive and original B receipts."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

r=Path(__file__).resolve().parent
workspace=r.parents[1]
r0=workspace/'R0_engineering_review'
d=Path('/data/evidence/single_layer_force_mpc_v01_pilot5')
def read(p): return json.loads(p.read_text())
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
freeze=read(r0/'freeze_manifest.json')['snapshot']
assert sha(r0/freeze['file'])==freeze['sha256']
source={k:v for k,v in freeze['members'].items() if k.startswith('workspace/scratch/single_layer_force_mpc_v01_pilot5/')}
for k,v in source.items():
    assert sha(workspace/k.removeprefix('workspace/'))==v,k
deps=read(d.parent/'single_layer_force_mpc_v01_pilot4_4/runtime_inputs44.json')['files']
bases={'wsl-coding':Path('/home/research/coding'),'scratch':workspace/'scratch','workspace':workspace,'evidence43':d.parent/'single_layer_force_mpc_v01_pilot4_3'}
for k,v in deps.items():
    key,path=k.split('/',1)
    assert sha(bases[key]/path)==v,k
captures={}
for name,lane in [('B_sci_0','S'),('host_B_0_1','E')]:
    rec=read(d/lane/'measurements'/name/'execution.json')
    assert rec['args']['arm']=='B' and rec['args']['provider'] is None
    for p,h in rec['modules'].values(): assert sha(Path(p))==h,p
    captures[name]={'args':rec['args'],'module_hashes':rec['modules']}
versions={}
for directory,manifest,key,version in [
    ('engineering_repair_r1_2','R1_2_manifest.json','files','source_id'),
    ('engineering_repair_r2_bcd','R2_BCD_manifest.json','runtime','staged_runtime_id'),
    ('engineering_repair_r2_a5','R2_A5_manifest.json','runtime','runtime_id')]:
    parent=r.with_name(directory)
    fields=read(parent/manifest)
    for f,h in fields[key].items():
        assert sha(parent/f)==h, f
    versions[directory]=dict(identity=fields[version],files=len(fields[key]))
(r/'evidence/frozen.json').write_text(json.dumps(dict(snapshot=freeze['sha256'],p5_files=len(source),
    runtime_inputs=len(deps),original_B=captures,versions=versions),indent=2))
print('Frozen files verified', versions)
