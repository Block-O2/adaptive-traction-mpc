from matrix import *
import random
assert not Path('cd_lock.json').exists()
p=locked()
p['jobs']={k:v for k,v in p['jobs'].items() if v['group']!='off'}
rng=random.Random(921437)
for i in range(8):
    name=f'V{i+1:02d}'
    def sym(r):return round(rng.uniform(-r,r),4)
    p['bodies'][name]=dict(p['bodies']['P00'],mass1=1+sym(.09),mass2=1+sym(.09),k1=10+sym(1.5),k2=10+sym(1.45),
        d1=5+sym(1.1),d2=5+sym(1.1),L1=1+sym(.012),L2=1+sym(.012),rest1=5+sym(1),rest2=10+sym(1))
    p['jobs'][name]=dict(p['jobs']['P00'],person=name,group='blind')
for i,(id,t,w,k1,k2,d1,d2) in enumerate([
    ('P00',2.2,.7,1.2,0,0,0),('P00',2.8,.75,0,0,1.7,-.8),('C05',3.3,1.,-1.8,0,0,0),
    ('P00',2.55,.85,0,1.05,0,0),('P00',3.15,1.,-1.15,0,0,0),
    ('P00',2.35,.9,0,0,-1.45,1.05),('P00',3.45,.95,.95,-.7,0,0)]):
    p['jobs'][f'R{i+1:02d}']=dict(p['jobs'][id],group='change' if i<3 else 'blind_change',
        change=[t,w,k1,k2,d1,d2])
p['inject']=[dict(run='shock_'+x['person']+'_'+str(x['start']),base=x['person'],start=x['start'],n=x['count'],delta=[0,x['dFz'],x['dMy']]) for x in p['shocks']]
for i in range(8):
    p['inject'].append(dict(run=f'pulse{i+1}',base=f'V{i+1:02d}',start=rng.randint(120,1450),n=rng.randint(10,28),delta=[2.,(-1)**i*rng.uniform(7,13),(-1)**(i+1)*.85]))
    p['inject'].append(dict(run=f'offset{i+1}',base=f'V{i+1:02d}',start=rng.randint(350,880),n=5000,delta=[-.38,(-1)**i*.98,(-1)**(i+1)*.10]))
dump('cd_cases.json',p)
csvsave('tables/cd_matrix.csv',[dict(run=k,**v,**p['bodies'][v['person']]) for k,v in p['jobs'].items()])
csvsave('tables/inject.csv',p['inject'])
dump('cd_lock.json',dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),files={f:digest(f) for f in ['CD_PROTOCOL.md','register.py','cd_cases.json','tables/cd_matrix.csv','tables/inject.csv','lock.json','../iHEAR-HI3-C3-AB/versions/B2/manifest.json']}))
print(len(p['jobs']),digest('cd_lock.json'))
