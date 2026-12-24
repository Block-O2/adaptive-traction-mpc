"""Recalculate both P00 scorecards and compare each physical array with the frozen digests."""
from pathlib import Path
import json,sys,hashlib,csv,os
root=Path(os.environ['IHEAR_ROOT'])
r=Path.cwd()
sys.path.insert(0,str(r))
import audit,score_pairs
import numpy as np
person=sys.argv[1]
ref=audit.read(root/'evidence/array_hashes.json')
gold=list(csv.DictReader((root/'evidence/five/task.csv').open(encoding='utf-8-sig')))
report={}
for arm in ['B16','RT7a']:
    d=audit.directory(person,arm)
    if not d.is_dir():raise FileNotFoundError('Run both B16 and RT7a before scoring')
    if arm=='B16':
        # Regenerate the export from the just-closed native session even if a replay file exists.
        audit.extract.get(person,'B16',d)
        mod=audit.baseline(person)[0]
    else:mod=audit.rt(person)[0]
    expected=ref[person+'_'+arm]
    with np.load(audit.file(person,arm),allow_pickle=False) as z:
        measures={k:[list(z[k].shape),str(z[k].dtype),hashlib.sha256(z[k].tobytes()).hexdigest()] for k in z.files if k!='source'}
    parts=score_pairs.measure(person,arm)[1]
    task=next(o for o in parts if o['phase']=='TASK')
    orig=next(i for i in gold if i['arm']==arm and i['person']==person)
    diff={k:float(task[k])-float(v) for k,v in orig.items() if k not in ('person','phase','arm') and float(task[k])!=float(v)}
    mismatches=[k for k in measures.keys()|expected.keys() if measures.get(k)!=expected.get(k)]
    report[arm]=dict(subject=person,arrays=len(measures),mismatches=mismatches,hashes=measures,task_deltas=diff,
        measures={k:float(task[k]) for k in ('duration_s','JF_Ns','JM_Nms','tracking_deg','jerk5','goal_ok','physical_ok')},
        fields=len(orig)-3,steps=len(np.load(audit.file(person,arm))['ctrl']))
    print(arm,report[arm]['measures'],diff,mismatches,flush=True)
    assert task['goal_ok']==task['physical_ok']==1
out=r/'results'/('compare_'+person+'.json')
out.write_text(json.dumps(report,indent=2))
assert all(not q['mismatches'] and not q['task_deltas'] for q in report.values()),'See '+str(out)
print('Exact array and score match',person)
