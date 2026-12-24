"""Immutable experiment queues, atomic on-policy checkpoints and development-only selection."""
from ppo import *
from infer_n import Policy
import fcntl
SUBJECTS={
 'X0':[1.6993,71.62,9.64,5.32,.9914,.9857,.7139,-.0011,.00153],
 'X1':[1.7397,80.14,10.49,4.91,.9884,.9972,.7176,.00137,.00195],
 'X2':[1.7218,76.32,11.14,5.47,.9971,.9878,.7083,-.00201,.00222],
 'X3':[1.7126,74.23,9.81,4.63,.9852,.9923,.7062,.00198,.00136],
 'X4':[1.7342,78.53,10.28,5.18,.9953,.9816,.7142,-.00157,.00201],
 'X5':[1.7069,73.37,11.09,4.88,.9906,.9943,.7118,.00086,.00176]}
CORE='study.py episode_n.py infer_n.py fusion.py fusion_checks.py networks.py objective.py ppo.py campaign.py protocol/design.md protocol/request.md protocol/physical.md protocol/physical_results.json protocol/budget.json'.split()
DEVPOINTS=[36]+list(range(64,1025,64))
def lock_protocol():
    extra=[R/base(h,s)/'metrics.json' for h in TRAIN for s in NOISE]
    assert all(read(f)['verified'] for f in extra)
    assert len({tuple(x) for x in SUBJECTS.values()})==6
    proto=dict(train=TRAIN,noise=NOISE,dev=DEV,eval_points=DEVPOINTS,seeds=SEEDS,test=SUBJECTS,test_seeds=TESTSEEDS,
        sigma=.20,lambda_gae=LAM,gamma=GAMMA,clip=CLIP,epochs=4,batch_episodes=6,minibatch=1024,
        normalizer=scales(),amplitude=read(P/'protocol/physical_results.json')['chosen'],
        comparison=ARMS,files={str(k):sha(k) for k in [*(P/n for n in CORE),*extra,
        T/'protocol/validation.json',A/'metrics15.py',B/'reduce.py',L/'audit.py']})
    once(P/'protocol/formal.json',proto)
    return proto

def sequence(seed):
    rng=np.random.default_rng(seed)
    queue=[(h,0) for h in TRAIN]
    while len(queue)<1024:
        block=[(h,s) for h in TRAIN for s in NOISE]
        rng.shuffle(block)
        queue+=block
    return queue[:1024]
def weights(seed,i):
    f=path(seed,i)/'actor.npz'
    return dict(version=i,train_seed=seed,weights=str(f),hash=sha(f),fraction=read(P/'protocol/formal.json')['amplitude'])
def decision(seed,i):
    w=weights(seed,i)
    jobs={'dev_B_'+h:job(h,split='dev',dense=True) for h in DEV}
    jobs.update({f'dev_{seed}_{i}_{h}':job(h,arm='F',split='dev',dense=True,**w) for h in DEV})
    return jobs

def rank(names):
    rows=[summary(n) for n in names]
    ok=[s for s in rows if s['verified']]
    gains=np.mean([[s['quality']['gain'],-100*s['quality']['dF']/(s['phases']['TASK']['fmean']-s['quality']['dF']),
                       s['return_gain']] for s in ok],axis=0) if ok else np.zeros(3)
    q=sum(s['quality']['Q5'] for s in ok)
    return dict(key=[len(ok),q,float(gains@[.45,.25,.30])],gains=gains.tolist(),names=names)
def panel(seed,i,width):
    jobs=decision(seed,i)
    batch(jobs,min(width,3))
    r=rank([n for n in jobs if not n.startswith('dev_B')])
    once(P/'logs'/f'dev_{seed}_{i}.json',r)
    choices=[(read(P/'logs'/f'dev_{seed}_{k}.json')['key'],k) for k in DEVPOINTS if k<=i]
    _,best=max(choices,key=lambda t:(t[0],-t[1]))
    once(P/'logs'/f'best_{seed}_{i}.json',weights(seed,best))
    log(dev=seed,version=i,rank=r,best=best)
def name(seed,k):return f'tr_{seed}_{k:04d}'
def run(seed,limit,width):
    assert seed in SEEDS and limit in DEVPOINTS
    if (P/'protocol/frozen.json').exists():raise RuntimeError('sealed before test')
    if limit>512:assert read(P/'protocol/extension.json')['limit']>=limit
    if seed!=SEEDS[0] or limit>256:assert (P/'logs/n2_pass.json').exists()
    if limit>36:assert (P/'logs/n1_pass.json').exists()
    q=sequence(seed)
    i=0
    load(seed,0)
    while i<limit:
        end=min(i+6,next(p for p in DEVPOINTS if p>i))
        if not path(seed,end).exists():
            check()
            w=weights(seed,i)
            jobs={name(seed,k+1):job(*q[k],arm='F',split='train',seed=seed*10000+k,
                    dense=(k==0 or (k+1)%64==0),stochastic=True,**w) for k in range(i,end)}
            batch(jobs,width)
            stat=update(seed,i,list(jobs))
            log(ppo=seed,version=end,kl=stat['final_kl'],grad=stat['actor_grad'],
                change=stat['actor_change'],N=stat['samples'],ev=stat['ev_after'])
            failed=[n for k in range(max(1,end-11),end+1) if not summary(n:=name(seed,k))['verified']]
            if len(failed)>3:raise RuntimeError(('failure diagnosis',failed))
        i=end
        if i in DEVPOINTS and not (P/'logs'/f'best_{seed}_{i}.json').exists():panel(seed,i,width)
    if seed==SEEDS[0] and limit==36:
        batch({'after_off':job(split='recheck')})
        assert summary('after_off')['hashes']==summary('off')['hashes']
        state=load(seed,36)
        verify=Policy(path(seed,36)/'actor.npz',0)
        with np.load(R/f'dev_{seed}_36_U0/action.npz') as z:
            assert all(np.array_equal(verify.sample(x,False)[2],u) for x,u in zip(z['observation'],z['sampled_action']))
        logs=[read(path(seed,k)/'update.json') for k in range(6,37,6)]
        assert all(x['actor_change']>0 and x['critic_change']>0 for x in logs)
        once(P/'logs/n1_pass.json',dict(seed=seed,version=36,updates=len(logs),steps=sum(x['samples'] for x in logs),
             restore=True,after_off=True,all_actor_actions=True))
    if seed==SEEDS[0] and limit==256:
        rows=[summary(name(seed,k)) for k in range(1,257)]
        stats=dict(train_complete=sum(s['verified'] for s in rows),train_Q5=sum(bool(s.get('quality',{}).get('Q5')) for s in rows),
                   dev=[read(P/'logs'/f'dev_{seed}_{k}.json') for k in DEVPOINTS if k<=limit])
        once(P/'logs/n2_pass.json',stats)
        log(n2=stats)
def controls(width):
    jobs={'dev_'+a+'_'+h:job(h,arm=a,split='dev',dense=True) for a in ARMS for h in DEV}
    batch(jobs,width)
def main():
    lock=(P/'logs/campaign.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    check()
    protocol=lock_protocol()
    assert sha(P/'protocol/formal.json')
    op=sys.argv[1]
    width=int(sys.argv[2]) if len(sys.argv)>2 else 3
    assert 1<=width<=6
    if op=='n1':run(SEEDS[0],36,width)
    elif op=='n2':run(SEEDS[0],256,width)
    elif op=='n3':
        for s in SEEDS:run(s,512,width)
        controls(3)
    elif op=='controls':controls(min(width,3))
    else:raise ValueError(op)
if __name__=='__main__':main()
