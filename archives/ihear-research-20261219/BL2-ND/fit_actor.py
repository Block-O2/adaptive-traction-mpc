"""Positive control for function approximation. Train only on exposed D/N, then inspect U."""
from reach import *
import torch,networks,h_campaign as hc
def samples(humans):
    ss=[];tx=[];us=[]
    for h in humans:
        rp=R/'paired_R17v' if h=='D0' else hist('R17v',h) if h in st.DEV else result('direct_R17v_'+h)
        assert rp and m(rp)['verified']
        for p in (oldbase(h),rp):
            for e in events(p):
                if e['obs']['phase']=='HOLD':continue
                o=e['obs']
                act=dict(kind='expanded',**controller('R17v')['fixed']['R1']) if e['site']=='R1' else dict(kind='B')
                u=target(o,act)[0]
                tx.append(observe(o)[0]);us.append(u)
                ss.append((h,p.name,e['site'],o))
    return ss,np.array(tx),np.array(us)
def main():
    assert set(st.TRAIN).isdisjoint(st.DEV)
    train,x,u=samples(st.TRAIN)
    torch.manual_seed(146903);torch.set_num_threads(1)
    model=hc.Four()
    xx=torch.from_numpy(np.clip(x/SCALE,-8,8));y=torch.tensor(np.arctanh(u),dtype=torch.float32)
    log=[]
    opt=torch.optim.Adam(model.net.parameters(),lr=3e-4)
    def loss():
        opt.zero_grad()
        val=(model.net(xx)-y).square().mean()
        val.backward()
        return val
    for k in range(3000):
        v=loss()
        opt.step()
        if k%200==0:log.append(dict(step=k,mse=v.item()))
    opt=torch.optim.LBFGS(model.net.parameters(),lr=1.,max_iter=300,tolerance_grad=1e-10,tolerance_change=1e-14,line_search_fn='strong_wolfe')
    opt.step(loss);log.append(dict(step=3000+opt.state[next(iter(model.net.parameters()))]['n_iter'],mse=loss().item()))
    path=P/'copy_fit.npz'
    if not path.exists():networks.export(model,dict(scale=SCALE,center=np.zeros_like(SCALE)),path)
    pi=EventPolicy(path,0)
    assert np.max(abs(model.net(xx).detach().numpy()-np.array([pi.mean(obs) for obs in x])))<1e-5
    test,x2,u2=samples(st.DEV)
    rows=[]
    for ds,(s,X,Y) in [('fit',(train,x,u)),('held_U',(test,x2,u2))]:
        dist=cdist(X/SCALE,x/SCALE);du=cdist(Y,u,metric='chebyshev')
        dist[du<.1]=np.inf
        for idx,(h,n,site,o) in enumerate(s):
            goal=np.array([120.,120.] if site[0]=='O' else [5.5,9.5])
            rec=record((R/n) if (R/n).exists() else NEW/n)
            e=next(e for e in events(R/n if (R/n).exists() else NEW/n) if e['site']==site)
            goal=np.array(rec['decisions'][str(e['request'])]['goal'])
            act,r=suggest(pi,o,{})
            a=r['sampled_action']
            delta=abs(decode(Y[idx],o,goal)[0]-decode(a,o,goal)[0])*DEG
            rows.append(dict(set=ds,h=h,source=n,site=site,nearest_distinct=dist[idx].min(),
                err=max(abs(a-Y[idx])),pos_deg=max(delta[:2]),speed_deg_s=max(delta[2:]),
                **{f'u{i}':v for i,v in enumerate(a)},**{f'target{i}':v for i,v in enumerate(Y[idx])}))
    pd.DataFrame(log).to_csv(A/'fit_loss.csv',index=False)
    df=pd.DataFrame(rows);df.to_csv(A/'fit_residuals.csv',index=False)
    print(len(train),len(test),log[-1],sha(path));print(df.groupby('set')[['err','pos_deg','speed_deg_s','nearest_distinct']].agg(['min','mean','max']).to_string())
if __name__=='__main__':main()
