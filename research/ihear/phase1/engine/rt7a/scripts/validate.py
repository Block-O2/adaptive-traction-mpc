"""Offline verification only. Existing B1 files are read-only; work is written into the P2 directory."""
import os,sys,csv,json,hashlib,traceback,platform
from pathlib import Path
import numpy as np
from compare import verify,get,sha,B,PREV,V
sys.path.insert(0,str(PREV/'crosscheck'))
from check import arrays,H
from storage import R
os.chdir(B)
orig=PREV/'runs/final01'
ref=arrays(H,H,True)
def tab(n,q):
    if not q:return
    with (B/'tables'/(n+'.csv')).open('w',newline='') as h:
        w=csv.DictWriter(h,fieldnames=list(dict.fromkeys(k for v in q for k in v)));w.writeheader();w.writerows(q)
def normalize(p,n):
    d=get(p,n)
    return [Path(v).name if '/runs/' in v else v for v in d.get('cmd',d.get('command'))]
def physical(p):return np.vstack([np.load(p/'front.npz')['data'],np.load(p/'physical.npy')[1:]]) if (p/'physical.npy').exists() else np.load(p/'front.npz')['data']
def check(tag,actual):
    p=R/tag
    v,t,_,*args=(p/'arguments').read_text().split()
    assert args[:4]==['20','3000','9','10'] and args[-1]=='cpu=15,23,10'
    mode=args[4]
    assert (p/'exit').read_text().strip()=='0'
    snapshot=B/v
    assert all(sha(snapshot/Path(entry.split('  ')[1]).name)==entry.split('  ')[0] for entry in (p/'source.sha256').read_text().splitlines())
    assert sha(p/'compiled_span.cpp')==get(p,'compile_span.json')['sha']
    for n in ['compile.json','compile_span.json']:assert normalize(p,n)==normalize(orig,n)
    z=get(p,'shutdown.json')
    assert z['closed'] and z['lane_closed'] and z['reaped'] and z['executor_closed'] and z['fd']==-1
    assert not any(z[k] for k in ('extra_threads','slot','active','buffer','unknown','new_steps'))
    f=physical(p);n=len(f)
    assert z['step']==z['native_rows']==n and f.tobytes()==actual[:n].tobytes() and f.shape[1]==37
    h=hashlib.sha256(f.tobytes()).hexdigest()
    r=dict(tag=t,arm=v,mode=mode,n=n,exact_prefix=True,sha=h,compiled=sha(p/'compiled_span.cpp'),closed=True)
    if mode=='enforce' and z['first']:
        a=get(p,'front.json');g=get(p,'grid.json') if (p/'grid.json').exists() else {}
        failure=a['error'] or g.get('first_failure')
        assert failure and z['first'] and z['first']['step']+z['first']['issued']==n
        assert z['first']['message']==failure.get('failure',failure.get('reason'))
        r.update(reason=z['first']['message'])
        verify(tag)
    else:
        if mode=='enforce':
            assert get(p,'grid.json')['first_failure'] is None and get(p,'front.json')['error'] is None and get(p,'stage.json')['enforce']
            r.update(reason='COMPLETE')
        for fname in ['prediction.npz','history_windows.json','interfaces.npz','physics.json','clock.csv']:
            assert sha(p/fname)==sha(orig/fname),fname
        observed=arrays(B/'raw'/tag,p)
        if mode=='enforce':
            from strict_ledger import check_full
            assert all(ref[k]==observed[k] for k in ref if k!='receipts')
            check_full(p,ref['receipts'],observed['receipts'])
        else:assert all(ref[k]==observed[k] for k in ref)
        assert n==88840 and z['status']=='COMPLETE' and z['last_physical']==4441 and z['writer']==4442 and not z['first']
        assert not (p/'backup.npy').exists()
        dest=B/'checks'/tag
        if not (dest/'identity.json').exists() or (mode=='science' and not (dest/tag/'evaluator.json').exists()):
            verify(tag)
        comparisons=get(dest,'identity.json')
        assert comparisons['session_sha']==h and not comparisons['mismatch'] and len(comparisons['comparisons'])==47
        r.update(fields=47,decisions=len(json.loads(observed['planning'])),candidates=len(observed['candidates'].splitlines()),
                response_windows=2394,guard_rows=len(json.loads(observed['prewrite.json'])))
        if mode=='science':
            scorer=get(dest/tag,'evaluator.json')
            baseline=get(PREV/'checks/final01/final01','evaluator.json')
            assert all(scorer[k]==baseline[k] for k in ('sha256','sha256_adapter'))
            score=get(dest/tag,'scoring/score.json')
            r.update(passed=sum(score['conditions'].values()),age=score['maximum_plan_activation_age_ms'])
            assert score['pass'] and r['passed']==18
    print(t,n,h[:12],r.get('reason','COMPLETE'))
    (B/'checks'/tag).mkdir(exist_ok=True)
    (B/'checks'/tag/'verdict.json').write_text(json.dumps(r,indent=2))
    return r
if __name__=='__main__':
    for name in ['spin','providers']:
        assert {p.name:sha(p) for p in (B/name).iterdir() if p.is_file()}=={p.name:sha(p) for p in (B.parent/'BAT-4B.2-P1'/name).iterdir() if p.is_file()}
    f=physical(orig)
    tags=sys.argv[1:] or [p.name for p in sorted(R.iterdir()) if (p/'exit').exists() and (p/'exit').read_text().strip()=='0']
    bad=[]
    for t in tags:
        try:check(t,f)
        except Exception:
            traceback.print_exc();bad.append(t)
    tab('verification',[json.loads(p.read_text()) for p in sorted((B/'checks').glob('*/verdict.json'))])
    assert not bad,bad
