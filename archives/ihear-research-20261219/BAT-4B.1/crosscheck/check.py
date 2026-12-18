"""Offline comparison of ordered planner records with ca1. No controller imports."""
from pathlib import Path
import csv,gzip,hashlib,json,sys
from collections import Counter
H=Path(__file__).resolve().parent
B=H.parent
def digest(data):return hashlib.sha256(data).hexdigest()
def ungzip(p):return gzip.decompress(p.read_bytes())
def write(path,items):
    with path.open('w',newline='',encoding='utf-8') as w:
        g=csv.DictWriter(w,fieldnames=list(items[0]));g.writeheader();g.writerows(items)
def normalized(p,exclude):
    values=json.loads(p.read_bytes())
    assert isinstance(values,list)
    return json.dumps([{k:v for k,v in row.items() if k not in exclude} for row in values],
                      sort_keys=True,separators=(',',':'),allow_nan=False).encode()
plan_clocks=set('plan_marks solve_ms bat_ns start_ns selection_ns origin_host_ns proof_ms origin_capture_ns'.split())
trace_clocks={'capture'}
receipt_clocks=set('ack_ns apply_ns attempt_ns command_ready_ns conservative_activation_ns effective_activation_ns host_sensor_age_at_apply_ms_profile installed_ns offered_ns owner_commit_host_ns permit_ns receipt_allocated_ns receipt_allocator_attempt_ns return_ns sensor_veto_ns source_capture_ns stage_begin staged_at_ns'.split())
def arrays(raw,run,oracle=False):
    receipts=(B/'archive/oracle/ca1') if oracle else run
    q={k:ungzip(raw/(k+'.jsonl.gz')) for k in ['candidates','schedules']}
    q.update(planning=normalized(raw/'planning.json',plan_clocks),
             trace=normalized(receipts/'D_TRACE.json',trace_clocks),
             receipts=normalized(receipts/'receipts.json',receipt_clocks))
    for k in ['prewrite.json','joint_observation.json','history_time.npy','previews.json']:
        q[k]=(run/k).read_bytes()
    return q
def main():
    ref=arrays(H,H,True)
    candidates=[json.loads(line) for line in ref['candidates'].splitlines()]
    print('lane',Counter(r['lane'] for r in candidates),'status',Counter(r['status'] for r in candidates))
    print('cost records',sum('J' in r for r in candidates))
    results=[]
    roots=[B] if sys.argv[1:] else [B,B/'clean/workspace/BAT-4B.1',B/'release_check/workspace/BAT-4B.1']
    for root in roots:
        tags=sys.argv[1:] or [p.parent.name for p in sorted((root/'checks').glob('*/identity.json'))]
        for tag in tags:
            data=arrays(root/'raw'/tag,root/'runs'/tag)
            fail=[k for k in ref if data[k]!=ref[k]]
            assert not fail,(tag,fail)
            results.append(dict(tag=tag,candidate_rows=len(data['candidates'].splitlines()),
                schedule_rows=len(data['schedules'].splitlines()),planning_rows=len(json.loads(data['planning'])),
                prewrite_rows=len(json.loads(data['prewrite.json'])),**{k:digest(v) for k,v in data.items()}))
    print(len(results),'identical to ca1, excluding the explicit host clock fields')
    if not sys.argv[1:]:
        write(B/'tables/search.csv',results)
        write(B/'tables/search_reference.csv',[dict(file=p.name,source='BAT-ClosedLoop/raw/ca1' if p.name in ('planning.json','schedules.jsonl.gz','candidates.jsonl.gz') else 'evidence/ca1',sha256=digest(p.read_bytes())) for p in sorted(H.iterdir()) if p.is_file() and p.suffix!='.py'])
if __name__=='__main__':main()
