"""Only the 68 listed causal scalars cross the actor boundary. No simulation imports."""
import numpy as np
N=68
def scales():
    return np.r_[2,2,.8,1.3,[3.]*6,[1.]*6, [100.]*3,[12.]*3,[1.]*3,[.2]*3,
                 2,2,.8,1.3,.02,.02,.1,.1,60,30,1,1,1,2,2,2,2,30,10,
                 2,.4,.5,40,10,15,15,2,2,6,6,100,100,100,50,50,50,.01,.01,.005,1].astype('f')
def observation(x,q6,v6,wrench,prev,ref,b,phase,target,remaining,belief,cmd,delta,age,valid):
    z=np.concatenate((x,q6,v6,wrench,wrench-prev,ref,ref-x,b,phase,target,target-x[:2],remaining,
                      belief,cmd,delta,[age,float(valid)])).astype('f')
    assert z.shape==(N,)
    return z

class Policy:
    def __init__(self,weights,seed):
        with np.load(weights,allow_pickle=False) as w:
            self.layers=[(w[f'w{i}'],w[f'b{i}']) for i in range(4)]
            self.std=w['std'].astype(float)
            self.scale=w['scale']
            self.center=w['center']
        assert np.all(self.std>0) and np.all(self.scale>0)
        self.rng=np.random.default_rng(seed)
    def mean(self,obs):
        x=np.clip((obs-self.center)/self.scale,-8.,8.)
        for w,b in self.layers[:-1]:
            x=w@x+b
            x=np.maximum(0.,x)+np.expm1(np.minimum(x,0.))
        w,b=self.layers[-1]
        return (w@x+b).astype(float)
    def sample(self,obs,stochastic):
        mu=self.mean(obs)
        eps=self.rng.standard_normal(2) if stochastic else np.zeros(2)
        latent=mu+self.std*eps
        act=np.tanh(latent)
        logp=(-.5*(eps**2+np.log(2*np.pi))-np.log(self.std)
              -2*(np.log(2.)-latent-np.logaddexp(0.,-2*latent))).sum()
        return mu,latent,act,logp
