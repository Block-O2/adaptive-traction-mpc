from pathlib import Path
import json,hashlib,shutil,sys,importlib
R=Path(__file__).resolve().parent
old=R.parents[1]/'single_layer_force_mpc_v01_pilot3_1'
f=old/'final40'; src=R/'controller'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text())
if __name__=='__main__':
    src.mkdir(exist_ok=False)
    frozen=read(f/'freeze.json')['sha']
    for n,h in frozen.items():assert sha(f/n)==h,n
    for p in f.glob('*.py'):shutil.copy2(p,src/p.name)
    shutil.copytree(f/'source',src/'source')
    for n in ['cases.py','score.py','inspect_logs.py','noninferiority.py','metrics31.py','timing31.py']:shutil.copy2(old/n,R/n)
    manifest=read(old.parent/'single_layer_force_mpc_v01_pilot3/source_archive/manifest.json')
    for n,h in manifest.items():assert sha(Path('/home/research/coding')/n)==h,n
    sys.path.insert(0,str(src))
    import baseline,control,reference,force,driver_frozen
    from traction_mpc_stage5.full3d_adaptive_integration_v1 import runtime
    rec=dict(freeze=frozen,live_files=len(manifest),audit=sha(R.parent/'certification_audit_first_principles/Certification_Audit_ZH.md'),historical={n:sha(f/'runs/nominal'/n) for n in ('D_RESULT.json','plans.json','dense.npy')},loaded={m.__name__:[m.__file__,sha(Path(m.__file__))] for m in (baseline,control,reference,force,driver_frozen,runtime)})
    (R/'identity.json').write_text(json.dumps(rec,indent=2))
    print(rec['loaded'])
