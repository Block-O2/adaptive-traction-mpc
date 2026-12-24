"""Pre-registered C gate. Read-only authorization, no online scoring access."""
from matrix import *
from series import study
import shutil,math,sys
def sources():
    return {k:digest(k) for k in ['continuous.py','reliability.py','cd_lock.json','release.py','series.py']+
        ['shadow/'+k for k in ('mechanics.py','integral.py','qp.py','observer.py','nominal_interface.json')]}
def lock():
    m=Path('versions/C')
    m.mkdir()
    for k in sources():
        (m/k).parent.mkdir(exist_ok=True)
        shutil.copyfile(k,m/k)
    dump(m/'freeze.json',dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),sources=sources()))
def gate():
    p=study()
    assert read('versions/C/freeze.json')['sources']==sources()
    res=list(csv.DictReader(Path('tables/C_cases.csv').open(encoding='utf-8-sig')))
    assert [x['run'] for x in res]==list(p['jobs'])+[v['run'] for v in p['inject']]
    good=[{k:(float(v) if k not in ('run','group','reason','source','pair','recovery') and v else v) for k,v in r.items()} for r in res if r['frames']]
    def select(*g):return [x for x in good if x['group'] in g]
    def tot(xs,k):return sum(x[k] for x in xs)
    def peak(xs,k):return max(x[k] for x in xs)
    checks={};details={}
    checks['streams']=len(good)==87 and all(x['whole'] and x['errors']==0 and x['solves']==1+(x['frames']-57)//4 for x in good)
    for title,group,n in [('development',('main','new'),16),('blind',('blind',),5)]:
        z=select(*group)
        u=[x for x in z if x['fixed']>=.10]
        v=[x for x in z if x['fixed']-x['legacy']>=.05]
        wins=lambda a:sum(x['fixed']-x['final']>=.05 for x in a)
        details[title]=dict(count=len(z),eligible=len(u),retained=wins(u),legacy_opportunity=len(v),overlap=wins(v),
            initial=tot(z,'fixed')/len(z),final=tot(z,'final')/len(z),bad=tot(z,'bad'),legacy_bad=tot(z,'legacy_bad'))
        checks[title]=len(u)>=n and wins(u)>=.75*len(u) and tot(z,'final')<=.60*tot(z,'fixed')
    main=select('main','new')
    checks['already_good']=all(x['final']<=x['fixed']+.03 for x in main if x['fixed']<=.01)
    checks['harm']=tot(good,'bad')<=.05*tot(good,'updates') and peak(good,'worst')<=.15 and tot(main,'bad')<=.3*tot(main,'legacy_bad')
    checks['mass']=min(x['min_eig'] for x in good)>=.03
    checks['bias_noise']=all(x['final']<=x['fixed']+.05 for x in select('stress'))
    checks['offset']=all(x['final']<=x['fixed']+.10 for x in select('offset'))
    disturb=select('pulse')+[x for x in select('stress') if x['pair']]
    checks['recovery']=len(disturb)==18 and peak(disturb,'tail_excess')<=.05
    checks['Bk']=all(x['final']<=.10 for x in disturb if x['run'] in ('shock_Bk_128','shock_Bk_488'))
    checks['adapt']=len(select('blind_change'))==4 and tot(select('blind_change'),'adapt')>=3
    details.update(updates=tot(good,'updates'),bad=tot(good,'bad'),worst=peak(good,'worst'),min_eig=min(x['min_eig'] for x in good),
        max_tail=peak(disturb,'tail_excess'),adapt=tot(select('blind_change'),'adapt'))
    return dict(passed=all(checks.values()),checks=checks,details=details,sources=sources(),
      evidence={k:digest(k) for k in ['tables/C_cases.csv','tables/C_events.csv','tables/C_curves.csv','versions/C/freeze.json']})
def authorize():
    r=gate()
    if not r['passed'] or r!=read('tables/C_gate.json'):raise PermissionError('C not qualified')
if __name__=='__main__':
    if sys.argv[1]=='seal':lock()
    else:
        r=gate();print(r);dump('tables/C_gate.json',r)
