"""Fixed design. No controller imports or simulation."""
from pathlib import Path
import hashlib, csv, json, datetime
R=Path('.')
B=Path('../iHEAR-HI3-B')
C=Path('../iHEAR-HI3-C1')
def read(p): return json.loads(Path(p).read_bytes())
def digest(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def dump(p,x): Path(p).write_bytes((json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode())
def csvsave(p,rows):
    with Path(p).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        w.writeheader()
        w.writerows(rows)
def source():
    paths=[C/f for f in ('liveid.py','livebind.py','lab.sh','REPORT.md','measure.py','score_c1.py')]
    for sub in ['edge','providers','work','src','data','shadow']:
        paths.extend(x for x in sorted((C/sub).glob('*')) if x.is_file())
    paths.extend(B/x for x in ['plants.py','plant_io.py','nominal_interface.json','tables/conditions.csv'])
    paths.extend(B/x.name for x in sorted(Path('shadow').glob('*')) if (B/x.name).is_file())
    paths.extend(sorted((B/'data').glob('*B*.npz')))
    paths.extend([Path('../BAT-4B.4-D/baseline/manifest.json'),Path('../iHEAR-XH5/tables/truth.json')])
    return {p.as_posix():digest(p) for p in paths}
def plan():
    ref=list(csv.DictReader((B/'tables/conditions.csv').open(encoding='utf-8-sig')))
    keys=list(ref[0])[1:]
    base=dict(zip(keys,map(float,list(ref[0].values())[1:])))
    bodies={}
    for i in range(5):
        name=f'P0{i}'
        p=read(Path('../iHEAR-XH5/models')/name/'qualification_case.json')['physical']
        bodies[name]=dict(base,mass1=p['thigh_mass_scale'],mass2=p['shank_mass_scale'],L1=p['thigh_length_scale'],L2=p['shank_length_scale'])
    for r in ref:
        if r['case'] not in ('B0','T0','Bpush'):bodies[r['case']]={k:float(r[k]) for k in keys}
    ext=[dict(mass1=1.12),dict(mass1=.88),dict(mass2=1.12),dict(mass2=.88),
         dict(k1=13),dict(k2=7.5),dict(d1=3.3),dict(d2=7),dict(rest1=8),dict(rest2=12),
         dict(com2=.92),dict(L1=1.012,L2=.985),
         dict(mass1=1.06,mass2=.97,k1=11.5,k2=8.5,d1=4,d2=6,com1=.96,gyr2=1.1),
         dict(mass1=.92,mass2=1.08,L1=1.016,L2=.976,k1=9,k2=11,d1=6.1,d2=4.1,rest1=7,rest2=8,com2=1.04,gyr1=.88)]
    for j,o in enumerate(ext,1): bodies[f'C{j:02}']=dict(base,**o)
    assert len(set(tuple(b.values()) for b in bodies.values()))==len(bodies)==36
    for b in bodies.values():
        for i,fc in enumerate([.433,.43],1):
            c=fc*b[f'com{i}']
            assert 0<c<1 and (.3*b[f'gyr{i}'])**2 < c*(1-c)
    jobs={}
    def add(name,person,group='main',**kw):
        assert name not in jobs and person in bodies
        jobs[name]=dict(dict(person=person,group=group,scale=1.,seed=44104,noise_N=0.,noise_Nm=0.,
            bias_Fx=0.,bias_Fz=0.,bias_My=0.,push_N=0.,start_s=0.,width_s=0.,history='',pair='',tap='on'),**kw)
    for p in bodies:add(p,p)
    add('under','P01','stress',scale=.98)
    add('over','P04','stress',scale=1.02)
    for j,p in enumerate(['P00','Bk']):
        add('noise'+str(j),p,'stress',noise_N=.25,noise_Nm=.02,seed=30507+j)
        add('bias'+str(j),p,'stress',bias_Fx=-.3,bias_Fz=-1.2,bias_My=.12)
    for j,(p,t,w,f) in enumerate([('P00',.65,.16,6),('P00',2.6,.16,8),('P00',7.1,.32,12),('Bk',7.1,.32,12)]):
        add('push'+str(j),p,'stress',push_N=f,start_s=t,width_s=w)
    for tag in 'P00 under over Bm Bl Bk Bd Br Bc Bi Bx Tm Tl Tk Td Tr Tx Ty C01 C03 C12 C13 C14'.split():
        x=jobs[tag]
        add('fixed_'+tag,x['person'],'fixed',history=x['person'],pair=tag,scale=x['scale'],tap='off')
    for p in ['P00','Bk']:add('off_'+p,p,'off',pair=p,tap='off')
    hist={p:('B0' if p=='P00' else p if p.startswith('B') else 'H'+p) for p in bodies}
    shocks=[dict(person=p,start=k,count=18,dFz=10,dMy=-1) for p in ('P00','Bk') for k in (128,488,1420)]
    return dict(bodies=bodies,jobs=jobs,histories=hist,shocks=shocks)
def locked():
    lock=read('lock.json')
    for f,v in lock['plans'].items():assert digest(f)==v,f
    return read('design.json')
if __name__=='__main__':
    assert not Path('lock.json').exists()
    p=plan()
    dump('design.json',p)
    csvsave('tables/matrix.csv',[dict(run=k,**v,**p['bodies'][v['person']]) for k,v in p['jobs'].items()])
    csvsave('tables/history_plan.csv',[dict(person=k,source=v,**p['bodies'][k]) for k,v in p['histories'].items()])
    csvsave('tables/shocks.csv',p['shocks'])
    dump('lock.json',dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
          plans={p:digest(p) for p in ['matrix.py','protocol.md','design.json','tables/matrix.csv','tables/history_plan.csv','tables/shocks.csv']},sources=source()))
    print(len(p['jobs']),digest('lock.json'))
