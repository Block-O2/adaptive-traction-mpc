"""Read the same pinned input inventory as BAT, reporting clock and indexing assumptions."""
import csv,hashlib,re,sys,json,os,platform,shutil
from pathlib import Path
src=Path('../iHEAR-REP-1')
hits=[]; summary=[]
rx=re.compile(r'2394|2397|4442|4445|4791|3000\b|47\.42|\.00025|0\.00025|1\.?[eE]-10|phase_version|step\w*\s*\*\s*(?:dt|self\.(?:dt|timestep))|task_timeout_s|request\s*[!=]=\s*0|\.total[\s=<>]+2|REP_COUNT')
def scan(p,name):
    s=p.read_bytes()
    h=hashlib.sha256(s).hexdigest()
    summary.append([name,len(s),h])
    if p.suffix not in ['.py','.cpp','.sh']:return
    for i,l in enumerate(s.decode('utf8',errors='replace').splitlines(),1):
        if rx.search(l):hits.append([name,i,l.strip()[:340]])
for d in ('edge','providers','src','research','scripts'):
    for p in sorted((src/d).glob('*')):
        if p.is_file():scan(p,p.as_posix())
for p in ['README.md','报告.md','修改清单.md','config.json','checks/B03_continuity.json','checks/boundaries.json','checks/versions.json','tables/repetitions03.csv','tables/events03.csv','../BAT-4B.4-D/baseline/manifest.json','../BAT-4B.4-D/BAT-4B_基础控制器阶段总结.md','../RESEARCH_HISTORY.md','run.sh']:
    scan(src/p,p)
with open(src/'baseline/inputs.csv') as f:
    for r in csv.DictReader(f):
        name=r['member']
        if name.startswith('linux/'):p=Path(name[5:])
        elif name.startswith('workspace/'):p=Path('..')/name[10:]
        else:continue
        if p.suffix in ('.py','.cpp') and p.is_file():
            scan(p,name)
            assert summary[-1][-1]==r['expected'],name
for name,headers,data in [('dependency_review',['origin','line','excerpt'],hits),('read_inventory',['origin','bytes','sha256'],summary)]:
    with open('evidence/'+name+'.csv','w',newline='',encoding='utf-8-sig') as h:
        w=csv.writer(h);w.writerow(headers);w.writerows(data)
print(len(summary),len(hits))
