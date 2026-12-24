from study import *
from collections import Counter
def initial():
    from networks import init,export
    file=P/'protocol/initial.npz'
    if not file.exists():
        a,_,norm=init(SEEDS[0])
        export(a,norm,file)
    return dict(weights=str(file),hash=sha(file))
def run():
    w=initial()
    jobs={'zero':job(arm='zero',**w),'det0':job(arm='det',**w),'fault':job(arm='fault',**w)}
    for p in [*PH,'end']:
        for sign in [1,-1]:
            jobs['probe_'+p+str(sign)]=job(arm='pulse',section=p,sign=sign)
    for frac in [.05,.125,.25]:jobs['sine'+str(frac)]=job(arm='sine',fraction=frac)
    jobs['explore']=job(arm='explore',fraction=.125,seed=457,stochastic=True,**w)
    once(P/'protocol/qualification.json',jobs)
    if 'smoke' in sys.argv:
        batch({n:jobs[n] for n in ['zero','probe_OUTBOUND1','fault']})
        return
    batch(jobs)

if __name__=='__main__':run()
