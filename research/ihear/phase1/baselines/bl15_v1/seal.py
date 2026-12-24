"""Read native records, invoke unmodified BL0/BL1 qualification, then verify lossless storage."""
from pathlib import Path
import sys,os,time,gzip,hashlib,shutil,json,gc,traceback
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P.parent/'bl1_v1'))
import audit as a
import dataset_bl1 as d
import numpy as np
S=a.S=d.S=P/'scores'
R=a.R=d.R=P/'runs'
os.environ['BL0_HOME']=str(P)
def digest(f):
    h=hashlib.sha256()
    while block:=f.read(2**20):h.update(block)
    return h.hexdigest()
def archive(p):
    f=p/'native/runtime_artifacts.json'
    g=f.with_suffix('.json.gz')
    if not f.is_file():return
    assert f.resolve().parent.parent.parent==R
    with f.open('rb') as src:raw=digest(src)
    with f.open('rb') as src,gzip.open(g,'xb',compresslevel=1) as dst:shutil.copyfileobj(src,dst,2**20)
    with gzip.open(g,'rb') as b:assert digest(b)==raw
    a.r.dump(p/'lossless.json',dict(sha256=raw,n=f.stat().st_size,stored=g.stat().st_size))
    f.unlink() # Only a new BL1.5 temporary JSON, verified byte-for-byte above.

def details(p):
    f=p/'native/runtime_artifacts.json'
    t=time.monotonic()
    with (gzip.open(f.with_suffix('.json.gz'),'rb') if not f.exists() else f.open('rb')) as fp:r=json.load(fp)
    ev=d.events(p.name)
    status=d.score(p.name)
    check=[]
    for i,row in enumerate(ev):
        if row['gate']!='certified':continue
        ds=r['task_decisions']
        cur=ds[i] if i<len(ds) else {}
        start=cur.get('actual_schedule_start_physics_s')
        stop=ds[i+1].get('actual_schedule_start_physics_s') if i+1<len(ds) else None
        recs=[x for x in r['wall_physics']['command_receipts'] if start is not None and x['start_physics_s']>=start-1.e-9
              and (stop is None or x['start_physics_s']<stop-1.e-9) and x['applied'] and x['native_steps']>0]
        check.append(dict(i=i,site=row['site'],activated=cur.get('plan_activated'),start=start,
            positive=len(recs),steps=sum(x['native_steps'] for x in recs)))
        if status['verified']:
            x=status['events'][i]
            assert check[-1]['positive']==x['positive_receipts']>0 and cur['plan_activated']
            if 'expansion' in row:
                e=row['expansion']
                assert max(e['boundary'])<=1e-10
                assert np.allclose(e['actual'],x['target']+x['final_dq']+[x['plan_s']],rtol=0,atol=1e-12)
                plan=json.loads((p/'native/learning_transitions.jsonl').read_text().splitlines()[i])['selected_plan']['schedule']
                assert np.allclose(e['ref'],plan['start_q_rad']+plan['start_dq_rad_s'],rtol=0,atol=1e-12)
    dwell=r['sample_supported_dwell']
    acc=0.;hits=[]
    for i,y in enumerate(dwell,1):
        assert y['valid']==(y['original_at_goal'] and y['dwell_projection']['ready'])
        acc=acc+y['credited_s'] if y['two_valid_contiguous_samples'] else 0.
        if acc+1e-12>=.5:hits.append(i)
    if status['verified']:assert hits and hits[-1]==len(dwell)==status['phases']['HOLD']['n']
    hold=dict(first_s=hits[0]*.005 if hits else None,transition_s=len(dwell)*.005,
        outside=sum(not y['original_at_goal'] for y in dwell),projected_only=sum(y['original_at_goal'] and not y['dwell_projection']['ready'] for y in dwell))
    vals=r.get('activation_validations',[])
    a.r.dump(p/'proof.json',dict(certified=check,hold=hold,read_s=time.monotonic()-t,
            last_validation=None if status['verified'] or not vals else vals[-1]))
def score(p):
    t=time.monotonic()
    if not (S/(p.name+'.audit.json')).exists():a.score_run(p)
    if not (p/'proof.json').exists():details(p)
    archive(p)
    print('SEALED',p.name,round(time.monotonic()-t,3),flush=True)
    gc.collect()
if __name__=='__main__':
    failures=set()
    while True:
        for p in list(R.iterdir()):
            if p in failures or (p/'lossless.json').exists() or not (p/'events.json').exists() or not (p/'result.json').exists():continue
            if (p/'fork.json').exists() and not (p/'joined.json').exists():continue
            try:score(p)
            except Exception:traceback.print_exc();failures.add(p)
        if len(sys.argv)==1 or (P/'logs'/(sys.argv[1]+'.done')).exists():break
        time.sleep(6)
    if failures:raise RuntimeError(str(failures))
