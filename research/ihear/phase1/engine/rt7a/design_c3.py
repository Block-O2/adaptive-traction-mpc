"""Lock the full test set before collecting C3 outcomes. No controller imports."""
from matrix import *
ref=Path('../iHEAR-HI3-C2')
a=read(ref/'design.json')
p=dict(bodies=a['bodies'],jobs={k:v for k,v in a['jobs'].items() if v['group'] in ('main','stress','off')},shocks=a['shocks'])
add=[
 dict(mass1=1.13,mass2=.91,com1=1.03,com2=.955,d1=4.6,d2=5.4),
 dict(mass1=.9,mass2=1.14,k1=9.3,k2=10.6,rest1=6.5,rest2=8.5),
 dict(L1=.975,L2=.984,com1=.95,com2=1.055,gyr2=.91,k1=11.7,d2=6.4),
 dict(L1=1.023,L2=1.008,mass1=1.08,mass2=1.03,k1=10.8,k2=8.8,rest1=3.5,rest2=12.8),
 dict(rest1=8.6,rest2=6.4,d1=6.4,d2=3.6,gyr1=1.12,gyr2=.86),
 dict(L1=1.018,L2=1.041,mass1=.93,mass2=1.045,k1=8.7,k2=11.8,d1=4.2,rest2=9.3,com1=1.04)]
for n,v in enumerate(add,1):
    name=f'N{n:02}'
    p['bodies'][name]=dict(p['bodies']['P00'],**v)
    p['jobs'][name]=dict(p['jobs']['P00'],person=name,group='new')
assert len({tuple(b.values()) for b in p['bodies'].values()})==42
for b in p['bodies'].values():
    for i,fc in enumerate([.433,.43],1):
        c=fc*b[f'com{i}']
        assert 0<c<1 and (.3*b[f'gyr{i}'])**2<c*(1-c)
assert not any(j['history'] for j in p['jobs'].values())
assert not Path('lock.json').exists()
dump('design.json',p)
csvsave('tables/matrix.csv',[dict(run=k,**v,**p['bodies'][v['person']]) for k,v in p['jobs'].items()])
csvsave('tables/shocks.csv',p['shocks'])
frozen=[ref/f for f in ['REPORT.md','design.json','lock.json','tables/runs.csv','tables/assembly.csv','tables/phases.csv']]
for d in ['edge','providers','src','scripts','shadow','work']:
    frozen.extend(x for x in sorted((ref/d).glob('*')) if x.is_file())
frozen.extend(sorted((ref/'records').glob('*.npz')))
frozen.extend([Path('../BAT-4B.4-D/baseline/manifest.json'),B/'REPORT.md',C/'REPORT.md'])
dump('lock.json',dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
    plans={f:digest(f) for f in ['design_c3.py','matrix.py','protocol.md','design.json','tables/matrix.csv','tables/shocks.csv']},
    sources={x.as_posix():digest(x) for x in frozen}))
print(len(p['jobs']),digest('lock.json'))
