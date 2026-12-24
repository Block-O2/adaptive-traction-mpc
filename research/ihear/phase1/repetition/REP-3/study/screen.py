"""Equal-time counterfactuals, sensitivity and dual relaxation. No physical execution."""
from common3 import *
from poly import sample
from itertools import product
P=np.load('data/anchor.npz')
a,h,t,b=P['cuts']
T=h*.005;U=(b-t)*.005
D=P['ref'][:h+1];R=P['ref'][t:]
grid=np.linspace(0,1,h*20+1)
orig=sample(P['D'],grid*T);mirror=sample(P['R'],(1-grid)*U,-U/T)
caps=wr_metrics(P['z'][:h*20+1,31:37],T)
def trace(kind='mix',ah=0,ak=0,bumps=()):
    if kind=='mix':
        y=orig+np.tile([ah,ak],4)*(mirror-orig)
        for axis,center,width,amp in bumps:
            z=(grid-center)/width;w=np.maximum(1-z*z,0);dt=width*T
            y[:,axis::2]+=np.deg2rad(amp)*np.c_[w**4,-8*z*w**3/dt,8*(7*z*z-1)*w**2/dt**2,48*z*(3-7*z*z)*w/dt**3]
        return y
    return sh.evaluate(sh.shape(D,R,mode=kind,bumps=bumps),T,grid*T,True)
def check(x,duration):
    q,v,a,j=np.split(x,4,axis=1)
    tau=sum(m.terms(q,v,a).values());W=m.allocate(q,tau)
    row=wr_metrics(W,duration)
    g=m.margins(q).min(0)
    vm=abs(v).max(0)/sh.V;am=abs(a).max(0)/sh.ACC
    floor=g-np.array([0,2.950126,2.581129,2.350043,2.882546])*(duration/(len(q)-1))**2/8
    floor[1:]-=5e-9
    issues=[]
    if v.min()<-1e-8:issues.append('monotonicity')
    if q.min()<0 or q.max()>np.deg2rad(125):issues.append('ROM')
    if max(vm)>1+1e-8:issues.append('speed')
    if max(am)>1+1e-8:issues.append('acceleration')
    if row['Fmax']>200 or row['Mmax']>60:issues.append('mechanics')
    if floor.min()<.0001:issues.append('geometry')
    if duration>10:issues.append('phase_timeout')
    assert np.allclose(q[[0,-1]],D[[0,-1],:2],atol=1e-10) and np.max(abs(x[[0,-1],2:6]))<1e-6
    row.update(**kine(q,v,a,j),**integrals(q,tau,W,duration),**m.surface(q,W),
        gap_lower_mm=floor[1:].min()*1000,min_v=np.degrees(v.min()),v_h_ratio=vm[0],v_k_ratio=vm[1],
        a_h_ratio=am[0],a_k_ratio=am[1],screen='|'.join(issues) or 'sample_ok')
    return row,tau,W
def scale(x,F):return x/np.repeat([1,F,F**2,F**3],2)
def delta(row,base):
    for k in ['JF','JM','Favg','Fmax','Mmax','jRMS','aRMS','surface_rms','patch_peak','tau_h_abs','tau_k_abs']:
        row['pct_'+k]=100*(row[k]/base[k]-1)
    return row
def screen():
    alpha=[0,.05,.10,.15,.20,.25,.30,.40,.50,.75,1.]
    matrix=[dict(name=n,kind=kind,h=x,k=y) for n,kind,x,y in
        [('D0','mix',0,0),('MH','mix',1,0),('MK','mix',0,1),('MF','mix',1,1),('MG','G',0,0),('MT','T',0,0)]]
    for h0,k0 in product([0,.1,.25,.5,.75,1.],alpha):
        if (h0,k0) in [(e['h'],e['k']) for e in matrix]:continue
        matrix.append(dict(name='MK%d'%round(k0*100) if not h0 else 'H%dK%d'%(round(h0*100),round(k0*100)),kind='mix',h=h0,k=k0))
    for v in alpha[1:-1]:
        if (v,v) not in [(e['h'],e['k']) for e in matrix]:matrix.append(dict(name='M%d'%round(v*100),kind='mix',h=v,k=v))
    for v in [-.05,-.1,-.2]:matrix.append(dict(name='reverse%d'%round(-100*v),kind='mix',h=0,k=v))
    results=[];opt=[];series={};baseline={};registry={}
    for idx,f in enumerate(matrix):
        x=trace(f['kind'],f['h'],f['k'])
        durations=[('fixed',T),('return',U)]
        factor=max(1,np.max(abs(x[:,2:4])/sh.V),np.sqrt(np.max(abs(x[:,4:6])/sh.ACC)))
        if factor>1+1e-8:durations.append(('min_uniform',T*factor))
        if idx<6 or f['name'] in ['MK10','MK20','MK30','MK50']:registry[f['name']]=x
        for name,dur in durations:
            xx=scale(x,dur/T)
            data,tau,W=check(xx,dur)
            if not idx:baseline[name]=data.copy()
            results.append(dict(**f,clock=name,**delta(data,baseline.get(name,baseline['fixed']))))
            if name=='fixed':
                if f['name'] in registry:series[f['name']]=np.c_[xx,tau,W]
                for weight in [1.,1.05,1.1,1.2,1.3,1.5,2.]:
                    opt.append(dict(**f,multiplier=weight,**m.bounds(xx[:,:2],tau,dur,caps['Fmax'],caps['JM']*weight)))
        if idx%20==0:print(idx,f['name'],flush=True)
    for clock in ['fixed','return']:
        sub=[r for r in results if r['clock']==clock]
        for item,value in zip(sub,pareto(sub)):item['pareto']=value
    save('screen',results);save('budget',opt)
    np.savez('data/offline.npz',**series)
    write('checks/offline.json',dict(reference_T=T,return_T=U,computed_caps=caps,cases=matrix,
        weights=[1.,1.05,1.1,1.2,1.3,1.5,2.],grid=len(grid),screen='sample only',dt=DT))
    sens=[];local={}
    for axis in [0,1]:
        for center in np.arange(.15,.9,.05):
            for amp in [-1,1]:
                w=min(.18,center-.01,.99-center)
                co=[axis,round(float(center),3),round(w,3),amp]
                x=trace(bumps=[co])
                data=check(x,T)[0]
                sens.append(dict(axis=axis,center=center,width=w,amp=amp,**delta(data,baseline['fixed'])))
    save('sensitivity',sens)
    for p in sorted(Path('study/cases').glob('L*.json')):
        cfg=read(p)['shape'];x=trace(ak=cfg.get('k',0),bumps=cfg['bumps'])
        data=check(x,T)[0];local[p.stem]=dict(name=p.stem,**delta(data,baseline['fixed']))
    if local:save('local',local.values())
if __name__=='__main__':screen()
