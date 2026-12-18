"""One independent event-level H diagnostic. Keep F's frozen sources and queues immutable."""
from campaign import *
from h_policy import SCALE
from resource_n import headroom
import concurrent.futures
import random
HS=146903
POINTS=[32,64,128,192,256]
HE=P/'logs/h_ledger.jsonl'
def notice(**kwargs):
    info=js(dict(epoch=time.time(),**kwargs))
    with HE.open('a') as f:f.write(info+'\n')
    print(info,flush=True)
def folder(k):return C/f'h{HS}_{k:04d}'
def spec(k):
    f=folder(k)/'actor.npz'
    return dict(train_seed=HS,version=k,weights=str(f),hash=sha(f))
def formal():
    assert not (P/'protocol/frozen.json').exists()
    lock_protocol()
    assert all((P/'logs'/f'best_{s}_512.json').exists() for s in SEEDS)
    files=[P/k for k in ('protocol/H.md','h_episode.py','h_policy.py','h_campaign.py','protocol/formal.json',
           'protocol/authority.json','protocol/reach_matching.json','resource_n.py')]+[A/'expanded.py',T/'episode.py',B/'branch.py',B/'proposal.py']
    once(P/'protocol/h_formal.json',dict(seed=HS,points=POINTS,train=sequence(HS)[:256],scale=SCALE,files={str(k):sha(k) for k in files}))
class Four(Actor):
    def __init__(self):
        nn.Module.__init__(self)
        self.net=build(4)
        self.logstd=nn.Parameter(torch.full((4,),float(np.log(.2))))
def build(out):
    layers=[]
    for k in [len(SCALE),128,128]:
        a=nn.Linear(k,128)
        nn.init.orthogonal_(a.weight,gain=1.2);nn.init.zeros_(a.bias)
        layers.extend([a,nn.ELU()])
    a=nn.Linear(128,out);nn.init.zeros_(a.weight);nn.init.zeros_(a.bias)
    return nn.Sequential(*layers,a)
def save(k,state,d):
    a,c,ao,co=state
    target=folder(k)
    tmp=C/(target.name+'.pending_'+str(time.time_ns()))
    tmp.mkdir()
    norm=dict(scale=SCALE,center=np.zeros_like(SCALE))
    export(a,norm,tmp/'actor.npz')
    torch.save(dict(seed=HS,episodes=k,actor=a.state_dict(),critic=c.state_dict(),opt_actor=ao.state_dict(),
        opt_critic=co.state_dict(),norm=norm,torch_rng=torch.get_rng_state(),python=random.getstate(),
        numpy=np.random.get_state(),protocol=sha(P/'protocol/h_formal.json')),tmp/'state.pt')
    create(tmp/'update.json',d)
    create(tmp/'sha.json',{f.name:sha(f) for f in tmp.iterdir()})
    assert not target.exists()
    tmp.rename(target)
def restore(k):
    torch.manual_seed(HS);random.seed(HS);np.random.seed(HS)
    a,c=Four(),build(1)
    state=(a,c,*optimizer(a,c))
    if k==0 and not folder(k).exists():save(k,state,dict(start=True))
    for name,h in read(folder(k)/'sha.json').items():assert sha(folder(k)/name)==h
    d=torch.load(folder(k)/'state.pt',map_location='cpu',weights_only=False)
    assert d['protocol']==sha(P/'protocol/h_formal.json') and d['episodes']==k
    for item,key in zip(state,['actor','critic','opt_actor','opt_critic']):item.load_state_dict(d[key])
    random.setstate(d['python']);np.random.set_state(d['numpy']);torch.set_rng_state(d['torch_rng'])
    return state
def fit(k,names):
    state=restore(k);a,c,ao,co=state
    vec=lambda m:torch.cat([p.detach().flatten() for p in m.parameters()])
    start,before=vec(a),vec(c)
    parts=[]
    for name in names:
        j=read(R/name/'start.json')['job']
        assert j['split']=='train' and j['version']==k and j['hash']==spec(k)['hash'] and j['stochastic']
        if summary(name).get('no_action'):continue
        with np.load(R/name/'h_rollout.npz') as z:
            assert str(z['policy_version'])==j['hash']
            assert np.array_equal(np.tanh(z['latent']),z['sampled_action'])
            assert np.all(z['termination_status'][:-1]=='running') and z['termination_status'][-1]!='running'
            assert np.array_equal(z['next_observation'][:-1],z['observation'][1:])
            x=torch.from_numpy(np.clip(z['observation']/SCALE,-8.,8.))
            y=torch.tensor(np.cumsum(z['reward'][::-1])[::-1].copy(),dtype=torch.float32)
            parts.append((x,torch.from_numpy(z['latent']).float(),torch.from_numpy(z['logp']).float(),y))
    x,z,old,y=[torch.cat(v) for v in zip(*parts)]
    with torch.no_grad():
        err=float((a.density(x,z)[0]-old).abs().max())
        assert err<1.e-4
        v=c(x).flatten();adv=y-v
        aa=(adv-adv.mean())/(adv.std(unbiased=False)+1.e-8)
    stop=False;stats=[]
    for epoch in range(4):
        for idx in torch.randperm(len(x)).split(48):
            if len(idx)<8:continue
            logp,_=a.density(x[idx],z[idx])
            d=logp-old[idx];ratio=d.exp()
            loss=-torch.minimum(aa[idx]*ratio,aa[idx]*ratio.clamp(.8,1.2)).mean()
            val=.5*(c(x[idx]).flatten()-y[idx]).square().mean()
            if float((ratio-1-d).detach().mean())>.02:stop=True
            ao.zero_grad();co.zero_grad();loss.backward();val.backward()
            gs=[float(nn.utils.clip_grad_norm_(m.parameters(),.5,error_if_nonfinite=True)) for m in (a,c)]
            if not stop:ao.step()
            co.step()
            stats.append([loss.item(),val.item(),*gs])
    with torch.no_grad():
        delta=a.density(x,z)[0]-old
        rec=dict(zip(['policy_loss','value_loss','actor_grad','critic_grad'],np.mean(stats,0)))
        rec.update(from_version=k,to_version=k+len(names),samples=len(x),ratio_log_error=err,stopped=stop,
          actor_change=float((vec(a)-start).norm()),critic_change=float((vec(c)-before).norm()),
          ev=variance(c(x).flatten(),y),kl=float((delta.exp()-1-delta).mean()),clip=float(((delta.exp()-1).abs()>.2).float().mean()),
          entropy=float(-old.mean()),sigma=a.logstd.exp().tolist(),adv=np.percentile(adv.numpy(),[5,50,95]),episodes=names)
    assert rec['actor_change']>0 and rec['critic_change']>0 and np.isfinite(stats).all()
    save(k+len(names),state,rec)
    notice(update=rec)
def dispatch(jobs,cap=3):
    q=P/'logs'/('hbatch_'+hashlib.sha256(js(jobs).encode()).hexdigest()[:16]+'.json')
    once(q,jobs)
    rest=[]
    for n,j in jobs.items():
        if (R/n/'metrics.json').exists():assert read(R/n/'start.json')['job']==j
        else:rest.append(n)
    if not rest:return
    while True:
        mem,other=headroom()
        width=min(cap,3 if mem>=5850 and not other else 2 if mem>=4600 and other<4 else 1 if mem>=3300 and other<8 else 0)
        if width:break
        time.sleep(30)
    notice(batch=str(q),width=width,available=mem,others=other)
    def worker(cpu,n):
        check()
        if (R/n).exists():
            old=n+'__interrupted_'+str(time.time_ns())
            assert not (R/n/'metrics.json').exists()
            (R/n).rename(R/old)
            for f in S.glob(n+'.*'):f.rename(S/(old+f.name[len(n):]))
            notice(interrupted=n,kept=old)
        cmd=['bash',str(B/'py'),'h_episode.py',str(q),n]
        notice(begin=n,split=jobs[n]['split'],cpu=cpu,cmd=cmd)
        start=time.time()
        with (P/'logs'/(n+'.log')).open('a') as f:
            ret=subprocess.run(cmd,cwd=P,env={**os.environ,'CPU':str(cpu)},stdout=f,stderr=subprocess.STDOUT)
        notice(end=n,code=ret.returncode,seconds=time.time()-start)
        if ret.returncode:raise RuntimeError(n)
    from queue import Queue
    slots=Queue()
    for i in range(width):slots.put(2*i+2)
    failed=__import__('threading').Event()
    def take(n):
        if failed.is_set():return
        c=slots.get()
        try:worker(c,n)
        except BaseException:failed.set();raise
        finally:slots.put(c)
    with concurrent.futures.ThreadPoolExecutor(width) as ex:list(ex.map(take,rest))
def qualify():
    restore(0)
    jobs={'h_'+tag:job(arm='H',split='recheck',**spec(0),**kw) for tag,kw in [
          ('zero',{}),('plus',dict(pulse=1)),('minus',dict(pulse=-1)),('initial',dict(stochastic=True,seed=76491))]}
    dispatch(jobs,2)
    assert summary('h_zero')['hashes']==summary('off')['hashes']
    for n in ['h_plus','h_minus']:
        m=summary(n)
        assert m['h_activated']>0 and not m['missing'] and m['hashes']!=summary('off')['hashes']
        with np.load(R/n/'native/trace.npz') as x,np.load(R/'off'/'native/trace.npz') as y:
            for key in ['cr12_actuator_command_nm','physical_cuff_force_world_n','evaluation_only_human_state_rad_rad_s']:
                l=min(len(x[key]),len(y[key]))
                assert not np.array_equal(x[key][:l],y[key][:l])
    assert all(summary(n)['verified'] for n in jobs)
    once(P/'logs/h_pass.json',{n:[summary(n)[k] for k in ['verified','h_steps','h_activated','missing','h_reward']] for n in jobs})
def train():
    assert (P/'logs/h_pass.json').exists()
    queue=sequence(HS)
    for k in range(0,256,8):
        check()
        if not folder(k+8).exists():
            jobs={f'htr_{i+1:04d}':job(*queue[i],arm='H',split='train',stochastic=True,seed=HS*10000+i,**spec(k)) for i in range(k,k+8)}
            dispatch(jobs)
            fit(k,list(jobs))
        last=[summary(f'htr_{i:04d}') for i in range(max(1,k-3),k+9)]
        if sum(not x['verified'] for x in last)>3:raise RuntimeError(('H physical failure diagnosis',k+8))
        if k+8 in POINTS:
            end=k+8
            jobs={f'hdev_{end}_{h}':job(h,arm='H',split='dev',**spec(end)) for h in DEV}
            dispatch(jobs)
            r=rank(list(jobs));once(P/'logs'/f'hdev_{end}.json',r)
            scores=[(read(P/'logs'/f'hdev_{q}.json')['key'],q) for q in POINTS if q<=end]
            best=max(scores,key=lambda t:(t[0],-t[1]))[1]
            once(P/'logs'/f'hbest_{end}.json',spec(best))
            notice(dev=end,rank=r,best=best)
def main(mode):
    keeper=(P/'logs/campaign.lock').open('a');fcntl.flock(keeper,fcntl.LOCK_EX|fcntl.LOCK_NB)
    check()
    assert subprocess.check_output(['git','branch','--show-current'],text=True).strip()=='codex/bl0-recovery'
    assert subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()=='1adb1de177d6f5f32de6d01c4e629cbfae9ce121'
    assert mode in ['qual','train','test']
    if mode=='test':
        freeze=read(P/'protocol/frozen.json')
        for file,h in freeze['files'].items():assert sha(file)==h
        subset={n:j for n,j in freeze['jobs'].items() if j['arm']=='H'}
        assert len(subset)==12
        dispatch(subset)
        notice(complete_h_test=True)
        return
    formal()
    if mode=='qual':qualify()
    else:train()
if __name__=='__main__':main(sys.argv[1])
