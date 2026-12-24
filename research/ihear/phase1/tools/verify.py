"""Cross-check the included archived results using only the standard library."""
import csv,hashlib,json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
e=root/'evidence'
def read(p):return json.loads(p.read_bytes())
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def rows(sub):
    with (e/sub).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def check(test):
    if not test:raise ValueError('archive cross-check failed')
tasks=rows('five/task.csv')
expected={('P0'+str(i),a) for a in ('RT7a','B16') for i in range(5)}
check(len(tasks)==10 and {(r['person'],r['arm']) for r in tasks}==expected)
check(all(r['phase']=='TASK' and int(r['goal_ok'])==int(r['physical_ok'])==1 for r in tasks))
check(set(read(e/'array_hashes.json'))=={p+'_'+a for p,a in expected})
steps=sum(int(r['steps']) for r in tasks)
proof=read(e/'five/validation.json')
attempts=rows('five/attempts.csv')
check(steps==proof['task_steps']==552280 and proof['task_passed']==len(tasks))
check(len(attempts)==proof['attempts']==15 and len([r for r in attempts if int(r['steps'])==0])==proof['pre_controller_exits']==5)
for n,digest in read(e/'five/Final_C_sources.json').items():check(h(e/'realtime'/n)==digest)
strict=[r for r in rows('realtime/rt_verdict.csv') if r['mode']=='enforce' and not r['fault']]
failed=[r['case'] for r in strict if not int(r['complete'])]
check(len(strict)==14 and sorted(failed)==['Bk','C14','Ty'] and proof['Final_C_strict']=='11/14')
original={s.split('  ',1)[1]:s[:64] for s in (e/'five/delivery.sha256').read_text().splitlines() if '  ' in s}
verified=0
for f in (e/'five').glob('*'):
    key=('tables/' if f.suffix=='.csv' else 'output/pdf/' if f.suffix=='.pdf' else 'proof/')+f.name
    if key in original:
        check(h(f)==original[key])
        verified+=1
check(verified>=10)
origins=read(e/'package_origins.json')
edits=read(e/'relocations.json')
for k,h0 in origins.items():
    h1=h(root/k)
    check(h1==h0 or edits[k]==[h0,h1])
for k,v in read(e/'bl2n_original_hashes.json').items():check(origins['baselines/'+k[4:]]==v)
for r in tasks:
    print(r['person'],r['arm'],r['steps'],r['duration_s'],r['JF_Ns'],r['JM_Nms'])
print('Archived TASK 10/10,',steps,'steps. Original delivery digests checked:',verified)
print('Final-C enforce without injections 11/14. Incomplete:',failed)
print('Archive verified. No experiments executed.')

seal=read(root/'baselines/bl2_neural_v1/protocol/frozen.json')
check('Public inference' in seal['scope'])
actors=[*seal['selection'].values(),seal['high']]
check(len(actors)==4 and len({a['weights'] for a in actors})==4)
for name,expected in seal['files'].items():
    check(name.startswith('@BL/') and not name.endswith('.pt'))
    check(h(root/'baselines'/name[4:])==expected)
for actor in actors:
    check(seal['files'][actor['weights']]==actor['hash'])
for row in rows('five/videos.csv'):
    check(original[row['file']]==row['sha256'])
for name,values in read(e/'validation/compare_P00.json').items():
    check(not values['task_deltas'] and not values['mismatches'])
    check(values['hashes']==read(e/'array_hashes.json')['P00_'+name])
print(len(seal['files']), 'public policy inputs verified, including four actors')
