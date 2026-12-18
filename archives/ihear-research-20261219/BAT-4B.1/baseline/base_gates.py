"""Exactly the original R2-A.5 Scientific probe and assessor, in a private tree.
The only runtime delta is one independent STOP damping multiplier. Never runs
the engineering entry point, any device or any cross-case job.
"""
from pathlib import Path
from evidence import source_for,base
import os,sys,json,hashlib,shutil,subprocess,csv,time
out=Path(os.environ['CL_RUN']).resolve()
src=Path('../scratch/engineering_repair_r2_a5').resolve()
box=out/'bench'
r=box/src.name
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def copy(a):
    b=box/a.relative_to(src.parent)
    b.parent.mkdir(exist_ok=True,parents=True)
    assert not b.exists()
    shutil.copyfile(a,b)
    assert h(a)==h(b)
    return b
def sample(path):return json.loads(path.read_bytes())
def prepare(beta):
    assert beta in (.8,.9) and out.parent in (Path('runs').resolve(),base) and out==source_for(out.name).resolve()
    for f in src.glob('*.py'):copy(f)
    for f in (src/'runtime').rglob('*'):
        if f.is_file() and '.mpl' not in f.parts and '__pycache__' not in f.parts:copy(f)
    assert not any(p.is_symlink() for p in box.rglob('*'))
    rr=r/'runtime/robot_stop.py'
    text=rr.read_bytes()
    assert text.count(b'STOP_BETA = 0.8')==1
    rr.write_bytes(text.replace(b'STOP_BETA = 0.8',('STOP_BETA = '+str(beta)).encode()))
    manifest={str(p.relative_to(r)):h(p) for p in r.rglob('*') if p.is_file()}
    diff=[k for k,sha in manifest.items() if h(src/k)!=sha]
    assert diff==(['runtime/robot_stop.py'] if beta!=.8 else [])
    (out/'frozen.json').write_text(json.dumps(dict(changed=diff,source=str(src),files=manifest)))
    for f in (src.parent/'single_layer_force_mpc_v01_pilot1').glob('*.py'):copy(f)
    for n in ['zero/B','zero/outbound','zero/return_hold','zero/supervisor','gateB','B_runtime/comparison']:
        copy(src.parent/'single_layer_force_mpc_v01_pilot2'/(n+'.json'))
    copy(src.parent/'single_layer_force_mpc_v01_pilot4/identity.json')
    for name in ('trial.json','D_HANDOFF.json'):
        copy(src.parent/'engineering_repair_r2_bcd/evidence/qualified/runs/approach345'/name)
    return manifest
def confirm_sources(signature):
    # These are the isolated A.5 SCIENTIFIC probe cases, never engineering qualification.
    def data(tag,name):
        path=source_for(tag)/(name+'.csv')
        assert (path.parent/'exit').read_text().strip()=='0'
        return list(csv.DictReader(path.open()))
    p=sum([data(t,'pair') for t in ('sp0','sp1','sp3')],[])
    control=[(k['case'],k['beta'],k['servo_hash']) for k in p if k['beta']!='0.9']
    assert len(control)==1 and control[0][:2]==('approach350','1.0') and control[0][2]!=signature
    p=[k for k in p if k['beta']=='0.9']
    assert len(p)==8 and all(k['servo_hash']==signature and k['beta']=='0.9' and k['steps']=='20000'
            and k['writes']=='1000' and not k['findings'] and not k['fail'] and float(k['gap_mm'])>=0 for k in p)
    assert {x['case'] for x in p}=={'return7500_b08','outbound1500','outbound3000','hold6450','return12400',
            'above_tolerance','approach350','historical420'}
    a=data('gb0','probe')+data('gb1','probe')
    assert {x['tag'] for x in a}=={'above_tolerance','approach350','approach345','approach325','approach200'}
    assert all(x['servo']==signature and x['beta']=='0.9' and x['status']=='0' and x['verified']=='True'
            and x['writes']=='600' and not x['findings'] for x in a)
    source=(src/'qualification.sh').read_text().split('for tag in ')[1].split(';')[0].split()
    assert source=='no_plan first moving endpoint late_plan geometry force moment human_loss extra'.split()
    (out/'preconditions.json').write_text(json.dumps(dict(software_only=True,archived=p,comparison_only=control,scientific_prior=a,
          scope='A5 isolation, not Engineering Gate C',ordered=source)))
    return source
def main():
    beta=float(sys.argv[1]);manifest=prepare(beta)
    faults=confirm_sources(manifest['runtime/robot_stop.py']) if 'faults' in sys.argv[2:] else []
    if faults:assert sys.argv[2:]==['faults']
    env=dict(os.environ)
    # Only local probe code and the original WSL code it imports. No BAT
    # intercepts or tensor/workload settings from an unrelated study.
    env.pop('PYTHONPATH',None)
    for var in ('P43_DATA','P44_ID_ON','P5_ENGINE','P43_PROVIDER','P5_SERVICE','P44_SEARCH',
                 'PILOT41_FAST','P44_PERIOD_MS'):
        env.pop(var,None)
    results=[]
    for tag in faults or sys.argv[2:]:
        jobs={'above_tolerance':['above_tolerance','--ticks','600']}
        for t in (200,325,345,350):
            jobs['approach'+str(t)]=['extra','--at',str(t/1000),'--ticks','600']
        if faults:jobs={k:[k] for k in faults}
        assert tag in jobs
        start=time.monotonic_ns()
        def call(file,argv):
            return subprocess.run([sys.executable,'-B',str(r/file),*argv],cwd=r/'runtime',env=env).returncode
        ret=call('probe.py',[*jobs[tag],'--tag',tag])
        if ret:raise RuntimeError((tag,'probe',ret))
        result=call('score_task.py',[tag])
        f=r/'evidence/qualified/runs'/tag
        meta=sample(f/'trial.json');v=sample(f/'verified.json');m=sample(f/'metrics.json')
        assert meta['servo_sha256']==manifest['runtime/robot_stop.py'] and meta['beta']==beta
        assert all(h(r/k)==sha for k,sha in manifest.items())
        results.append(dict(tag=tag,beta=beta,elapsed=(time.monotonic_ns()-start)*1e-9,status=result,
             world=meta['trigger'],trigger=meta['requested_at_s'],verified=v['verified_window'],steps=m['steps'],
             writes=m['writes'],shank_mm=m['calibrated_m']['distal_shank_m']['minimum']*1e3,
             hold=m['hold_s'],findings='|'.join(m['findings']),servo=meta['servo_sha256']))
        with open(out/'probe.csv','w') as fh:
            w=csv.DictWriter(fh,fieldnames=results[0]);w.writeheader();w.writerows(results)
        if result or m['findings'] or not v['verified_window']:raise RuntimeError(('probe refusal',tag))
if __name__=='__main__':main()
