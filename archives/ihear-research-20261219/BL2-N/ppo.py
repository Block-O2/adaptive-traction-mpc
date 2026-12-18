"""Whole-episode on-policy PPO. Explicit masks also support a nonterminal collector boundary."""
from networks import *
import random
GAMMA=1.
LAM=.995
CLIP=.2
def gae(r,v,ended,following=0.):
    adv=np.zeros(len(r),np.float64)
    a=0.
    for i in range(len(r)-1,-1,-1):
        live=1.-float(ended[i])
        a=r[i]+live*GAMMA*following-v[i]+GAMMA*LAM*live*a
        adv[i]=a
        following=v[i]
    return adv

def optimizer(a,c):
    return torch.optim.Adam(a.parameters(),lr=1e-4,eps=1e-5),torch.optim.Adam(c.parameters(),lr=3e-4,eps=1e-5)
def path(seed,i):
    return C/f's{seed}_{i:04d}'
def snapshot(seed,i,state,diag):
    a,c,ao,co,norm=state
    folder=path(seed,i)
    tmp=C/(folder.name+'.pending_'+str(time.time_ns()))
    tmp.mkdir()
    export(a,norm,tmp/'actor.npz')
    torch.save(dict(seed=seed,episodes=i,actor=a.state_dict(),critic=c.state_dict(),opt_actor=ao.state_dict(),
       opt_critic=co.state_dict(),norm=norm,torch_rng=torch.get_rng_state(),python=random.getstate(),
       numpy=np.random.get_state(),protocol=sha(P/'protocol/formal.json')),tmp/'state.pt')
    create(tmp/'update.json',diag)
    create(tmp/'sha.json',{k.name:sha(k) for k in tmp.iterdir()})
    assert not folder.exists()
    tmp.rename(folder)
    return folder

def load(seed,i):
    a,c,norm=init(seed)
    ao,co=optimizer(a,c)
    folder=path(seed,i)
    if i==0 and not folder.exists():
        random.seed(seed);np.random.seed(seed)
        snapshot(seed,0,(a,c,ao,co,norm),dict(start=True))
    for k,h in read(folder/'sha.json').items():assert h==sha(folder/k)
    ck=torch.load(folder/'state.pt',map_location='cpu',weights_only=False)
    assert ck['seed']==seed and ck['episodes']==i and ck['protocol']==sha(P/'protocol/formal.json')
    for item,key in zip([a,c,ao,co],['actor','critic','opt_actor','opt_critic']):item.load_state_dict(ck[key])
    random.setstate(ck['python']);np.random.set_state(ck['numpy']);torch.set_rng_state(ck['torch_rng'])
    return a,c,ao,co,ck['norm']

def variance(v,y):
    return float(1-(v-y).var(unbiased=False)/(y.var(unbiased=False)+1e-12))
def update(seed,i,names):
    state=load(seed,i)
    a,c,ao,co,norm=state
    h=sha(path(seed,i)/'actor.npz')
    before=torch.cat([p.detach().flatten() for p in a.parameters()])
    cbefore=torch.cat([p.detach().flatten() for p in c.parameters()])
    episodes=[]
    for n in names:
        j=read(R/n/'start.json')['job']
        assert j['split']=='train' and j['stochastic'] and j['hash']==h and j['version']==i
        if summary(n).get('no_action'):continue
        with np.load(R/n/'action.npz') as d,np.load(R/n/'rollout.npz') as z:
            x=torch.from_numpy(np.clip((d['observation']-norm['center'])/norm['scale'],-8.,8.))
            u=torch.from_numpy(d['latent']).float()
            old=torch.from_numpy(d['logp']).float()
            assert str(z['policy_version'])==h and np.array_equal(np.tanh(d['latent']),d['sampled_action'])
            done=z['termination_status']!='running'
            assert np.all(~done[:-1]) and done[-1]
            assert np.array_equal(d['observation'][1:],z['next_observation'][:-1])
            with torch.no_grad():
                v=c(x).flatten()
                adv=torch.tensor(gae(z['reward'],v.numpy(),done),dtype=torch.float32)
            episodes.append((x,u,old,v,adv))
    assert episodes
    x,z,old,v,adv=[torch.cat(t) for t in zip(*episodes)]
    target=adv+v
    with torch.no_grad():
        initial=float((a.density(x,z)[0]-old).abs().max())
        assert initial<1e-4,initial
    normalized=(adv-adv.mean())/(adv.std(unbiased=False)+1e-8)
    traces=[]
    stop=False
    for epoch in range(4):
        for ids in torch.randperm(len(x)).split(1024):
            if len(ids)<64:continue
            logp,ent=a.density(x[ids],z[ids])
            d=logp-old[ids]
            ratio=d.exp()
            aa=normalized[ids]
            loss=-torch.minimum(ratio*aa,ratio.clamp(1-CLIP,1+CLIP)*aa).mean()
            vl=.5*(c(x[ids]).flatten()-target[ids]).square().mean()
            kl=(ratio-1-d).mean().item()
            if kl>.02:stop=True
            ao.zero_grad();co.zero_grad()
            loss.backward();vl.backward()
            ga=nn.utils.clip_grad_norm_(a.parameters(),.5,error_if_nonfinite=True)
            gc=nn.utils.clip_grad_norm_(c.parameters(),.5,error_if_nonfinite=True)
            if not stop:ao.step()
            co.step()
            traces.append([epoch,loss.item(),vl.item(),ent.mean().item(),kl,
                ((ratio-1).abs()>.2).float().mean().item(),ga.item(),gc.item(),float(not stop)])
    with torch.no_grad():
        da=float(torch.linalg.vector_norm(torch.cat([p.flatten() for p in a.parameters()])-before))
        dc=float(torch.linalg.vector_norm(torch.cat([p.flatten() for p in c.parameters()])-cbefore))
        lp,_=a.density(x,z)
        delta=lp-old
        ev=variance(c(x).flatten(),target)
        keys='epoch policy_loss value_loss entropy_normal kl clip_fraction actor_grad critic_grad stepped'.split()
        stats=dict(zip(keys,np.mean(traces,axis=0)))
        stats.update(seed=seed,from_version=i,to_version=i+len(names),samples=len(x),episodes=names,
          ratio_log_error=initial,ev_before=variance(v,target),ev_after=ev,
          adv_mean=adv.mean().item(),adv_std=adv.std(unbiased=False).item(),
          adv_quantiles=np.percentile(adv.numpy(),[0,5,50,95,100]),
          actor_change=da,critic_change=dc,final_kl=float((delta.exp()-1-delta).mean()),
          final_clip=float(((delta.exp()-1).abs()>.2).float().mean()),
          entropy_squashed_mc=float(-old.mean()),logstd=a.logstd.tolist(),stopped=stop,
          minibatch_keys=keys,minibatches=traces)
    assert da>0 and dc>0 and np.isfinite(traces).all()
    snapshot(seed,i+len(names),state,stats)
    return stats
