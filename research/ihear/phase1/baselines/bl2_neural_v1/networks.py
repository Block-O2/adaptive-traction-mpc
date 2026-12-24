"""Training only. Exported CPU actor has no critic and no optimiser."""
from study import *
from infer_n import scales,N
import torch
from torch import nn
torch.set_num_threads(1)

def network(out):
    layers=[]
    for i,j in [(N,128),(128,128),(128,128)]:
        layer=nn.Linear(i,j)
        nn.init.orthogonal_(layer.weight,gain=1.2)
        nn.init.zeros_(layer.bias)
        layers.extend([layer,nn.ELU()])
    layers.append(nn.Linear(128,out))
    nn.init.zeros_(layers[-1].weight)
    nn.init.zeros_(layers[-1].bias)
    return nn.Sequential(*layers)

class Actor(nn.Module):
    def __init__(self):
        super().__init__()
        self.net=network(2)
        self.logstd=nn.Parameter(torch.full((2,),float(np.log(.20))))
    def density(self,x,z):
        mean=self.net(x)
        ls=self.logstd.clamp(-3.,-.5)
        normal=torch.distributions.Normal(mean,ls.exp())
        jac=2*(np.log(2.)-z-nn.functional.softplus(-2*z))
        return (normal.log_prob(z)-jac).sum(1),normal.entropy().sum(1)
def init(seed):
    torch.manual_seed(seed)
    norm={'scale':scales(),'center':np.zeros(N,'f')}
    assert norm['scale'].shape==(N,)
    return Actor(),network(1),norm
def export(a,norm,file):
    d={**norm,'std':a.logstd.detach().clamp(-3.,-.5).exp().numpy()}
    for i,layer in enumerate(a.net[::2]):
        d[f'w{i}']=layer.weight.detach().numpy()
        d[f'b{i}']=layer.bias.detach().numpy()
    with file.open('xb') as f:np.savez_compressed(f,**d)
