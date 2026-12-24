"""Post-selection audits only. No alternative search or controller."""
from search import *
from reduce import get,put
from domain import one,intervals,first
from terminal_witness import endpoint_family
from decimal import Decimal as D,getcontext
from mathcheck import exact_jets
import pandas as pd
getcontext().prec=85
def interval(x,u,j):
    # 85-digit independent interval endpoints using the active branch of Q2
    h,v,a,b,vm,am,goal,p=map(lambda z:D(float(z)),(H,x.st.v[j],x.st.a[j],u,V[j],A[j],x.goal[j],x.st.p[j]))
    d=goal-p-h*(v+b)/2-h*h*a/12
    if not d and not b:return D(0),D('Infinity')
    if d<=0:return D(1),D(0)
    left=max(3*d/(vm+b),((25*b*b+60*am*d).sqrt()-5*b)/(2*am))
    disc=100*b*b-60*am*d
    right=(10*b-disc.sqrt())/(2*am) if disc>0 else (3*d/b if b else D('Infinity'))
    return left,right
def inside(l,r):
    z=float(l)
    if D(z)<l:z=float(np.nextafter(z,np.inf))
    return D(z)<=r
def rejected(xs):
    r=get('candidates')
    out=[]
    for z in r[(r.contract=='B')&r.status.isin(['motion','hull','intersection'])].itertuples():
        x=xs[z.id]
        (a,b),(c,d)=[interval(x,v,i) for i,v in enumerate((z.u0,z.u1))]
        if z.kind=='ind':
            real=a<=b and c<=d
            binary=inside(a,b) and inside(c,d)
        else:
            real=max(a,c)<=min(b,d)
            binary=inside(max(a,c),min(b,d))
        why=('real_empty' if not real else 'binary_empty' if not binary else
             'dual_zero' if z.u0==z.u1==0 else 'numeric_guard')
        out.append(dict(id=z.id,group=z.group,lane=z.lane,kind=z.kind,u0=z.u0,u1=z.u1,
                        status=z.status,why=why,lo0=a,hi0=b,lo1=c,hi1=d))
    df=pd.DataFrame(out);put('reject_audit',df)
    print(df.groupby(['group','status','why']).size())
def original(hist,known):
    rows=[]
    for x in hist:
        z=known[x.id];s=z['s'];d=z['d'];sel=d['selected'] or d.get('feasible_seed_repair')
        e=plan(x,'A',True)
        out=dict(id=x.id,selected=sel is not None)
        if sel is not None:
            u=np.asarray(sel['u']);fam='ind' if sel['family'].endswith('independent') else 'com'
            pair=np.array([u]);T,_=solve_times(x,pair);times=T[0 if fam=='ind' else 1]
            box=e.box
            arrival=[]
            for j in range(2):
                end=sum((piece_time(p) for p in s.plan.pieces[1:] if any(p.coefficients[j][1:])),F(0))
                arrival.append(float(end))
            out.update(kind=fam,in_box=bool(box is not None and np.all((box[:,0]<=u)&(u<=box[:,1]))),
                axis_error=np.max(abs(np.where(np.array(arrival)>0,times,0)-arrival)),
                time_error=abs(H+max(times)-s.duration_s),u0=u[0],u1=u[1])
            pts=e.rows()
            out['nearest']=min((np.linalg.norm((u-[r['u0'],r['u1']])/V) for r in pts if r['kind']==fam and r['status'] in ['screened','passed']),default=np.nan)
        ref=arc.Objective(x.ph,arc.Proxy(MODEL,x.residual()),arc.PARAMETERS).evaluate(e.chosen.s.plan)
        out.update(frozen_J_error=ref['J']-e.chosen.J,force_error=ref['JF_pred']-e.chosen.row()['JF'])
        assert abs(out['frozen_J_error'])<1e-7
        rows.append(out)
    df=pd.DataFrame(rows);put('representation',df)
    print(df.describe(include='all').T[['count','max']]);print('inside',df.in_box.sum(),'missing T',df[df.selected].time_error.isna().sum())
def scores(hist,stress,known):
    out=[];traces=[];vectors=[]
    for x in hist+stress:
        e=plan(x,'B',True)
        if not e.chosen:continue
        ch=e.chosen;s=ch.s
        assert certify_motion(s,arc.sch,arc.b)['accepted']
        b=Batch(x,s=s);t=np.unique(np.r_[np.linspace(0,s.duration_s,int(np.ceil(s.duration_s/.001))+1),
                     b.edges[0],min(s.duration_s,C)])
        i=np.zeros(len(t),int)
        q,v,a,j=b.eval(i,t)
        g=gaps(q);raw=FULL.calc('Full',q,v,a)
        w=raw+(t[:,None]<=C)*e.res
        fp=max(norm(raw[:,:3]).max(),norm(w[:,:3]).max());mp=max(norm(raw[:,3:]).max(),norm(w[:,3:]).max())
        assert fp<=200 and mp<=60 and np.min(g)>=x.floor
        assert np.all(g.min(0)+1e-13>=ch.lower)
        i0=np.searchsorted(t,C)
        assert t[i0]==C
        vectors.extend([dict(id=x.id,t=C,model=m,**dict(zip(['fx','fy','fz','mx','my','mz'],vec))) for m,vec in [('M0',w[i0]),('Full',raw[i0])]])
        r=dict(id=x.id,group=x.group,phase=x.phase,ms_points=len(t),maxF=fp,maxM=mp,
            shank_min=g[:,1].min(),shank_lower=ch.lower[1],margin=(g[:,1].min()-ch.lower[1]),
            force_step=norm(raw[i0:i0+1,:3])[0]-norm(w[i0:i0+1,:3])[0],
            step_vector=np.linalg.norm(e.res[:3]),time=s.duration_s,
            t_hip=max((t for t,p in zip(b.edges[0][1:],s.plan.pieces) if any(p.coefficients[0][1:])),default=0.),
            t_knee=max((t for t,p in zip(b.edges[0][1:],s.plan.pieces) if any(p.coefficients[1][1:])),default=0.))
        if x.group=='D':
            dv=known[x.id]['s']
            old=Batch(x,s=dv)
            q0=old.eval(np.zeros(1,int),np.array([C]))[0][0]
            dr=lambda y:np.diff(x.sign*(y-x.ph.start)/SPAN)[0]
            r.update(coord50=dr(q[i0]),Dcoord50=dr(q0))
            ti=np.array([C,min(s.duration_s,H)])
            r['hold_force']=np.sum(np.diff(t)*.5*(norm(w[:-1,:3])+norm(w[1:,:3]))*(t[:-1]>=min(r['t_hip'],r['t_knee'])))
            if x.id in ('0','9','58','69','94','116'):
                for kind,bat in [('fixed',b),('dv4',old)]:
                    tt=np.linspace(0,bat.end[0],801)
                    data=np.column_stack([tt,*bat.eval(np.zeros(len(tt),int),tt)])
                    traces.append(pd.DataFrame(data,columns='t qh qk vh vk ah ak jh jk'.split()).assign(id=x.id,role=kind))
        out.append(r)
    frame=pd.DataFrame(out);put('postcheck',frame);put('switch',pd.DataFrame(vectors));put('traces',pd.concat(traces))
    z=frame[frame.group=='D']
    print(z[['maxF','maxM','shank_min','shank_lower','step_vector','hold_force']].describe())
    print('hip first / knee first',sum(z.t_hip<z.t_knee),sum(z.t_knee<z.t_hip))
    print(frame.tail(8)[['id','shank_min','shank_lower','time']].to_string(index=False))
def further():
    s=get('comparisons');c=get('choices')
    for tag in 'AB':
        f=s[(s.contract==tag)&s.matched];g=c[(c.group=='D')&(c.contract==tag)]
        a=g[g.role=='fixed'].set_index('id');b=g[g.role=='dv4'].set_index('id')
        df=pd.DataFrame(dict(dt=(a.time-b.time)*(a.force_mean+b.force_mean)/2,
                             df=(a.force_mean-b.force_mean)*(a.time+b.time)/2,
                             dJF=a.JF-b.JF))
        assert max(abs(df.dt+df.df-df.dJF))<1e-10
        put('force_'+tag,df.reset_index())
        print(tag,df.mean().to_dict(),'mean rising',(df.df>0).sum(),'time down',(df.dt<-1e-9).sum(),
            'jf down',(df.dJF<0).sum(),'jerk rise',(f.j2_minus_dv4>0).sum(),'below90',(f.retention<.90).sum())
        print('min retention',f.nsmallest(1,'retention')[['id','gain','J_minus_dense','retention']].to_dict('records'))
    a=c[(c.role=='fixed')&(c.group=='D')]
    print('AB digest changes',(a[a.contract=='A'].digest.to_numpy()!=a[a.contract=='B'].digest.to_numpy()).sum())
    z=get('timings').query('rep>=0 and group=="D"')
    print(z[['attempts','motion_ok','dyn_nodes','quad_nodes','check_nodes','rechecks','bytes']].describe().T)
    print(z.nlargest(3,'outer')[['rep','id','attempts','outer','check','assemble','dynamics','refine']].to_string(index=False))
    print('D max age',s.age.max())
    print('domain + failures')
    details=[]
    for x in inputs()[0]+inputs()[1]:
        if x.id=='50':
            sel=inputs()[2]['50']['d']['selected']
            print('history #50',sel,[interval(x,v,j) for j,v in enumerate(sel['u'])])
        if x.group!='D' and bounds(x)[0] is not None:
            box=bounds(x)[0]
            t=np.linspace(0,H,101)[:,None];z=t/H
            v=x.st.v;a=x.st.a
            for k in [0,1]:
                u=box[[0,1],[k,1-k]]
                b=3*(u-v)-2*H*a;d=2*(v-u)+H*a
                q=x.ph.start+x.sign*(x.st.p+H*z*(v+z*(H*a/2+z*(b/3+z*d/4))))
                g=gaps(q)[:,1]
                details.extend([dict(id=x.id,corner=k,t=s,hip=p[0],knee=p[1],shank=gap) for s,p,gap in zip(t[:,0],q,g)])
                if x.id in ('n','n1','R12_return_hip_held') and k==int(x.sign[0]>0):
                    print(x.id,g[0],g[50],g[100],min(g),np.argmin(g))
        if bounds(x)[0] is not None:continue
        print(x.id,[(one(F(g)-F(p),v,a,vm,am)[1],g-p,H*v/2+H**2*a/12) for g,p,v,a,vm,am in zip(x.goal,x.st.p,x.st.v,x.st.a,V,A)])
    put('challenge_bounds',pd.DataFrame(details))
if __name__=='__main__':
    hist,stress,known=inputs()
    ep,info=endpoint_family(hist[58].ph,hist[58].st,arc.sch)
    assert np.array_equal(ep.goal,hist[58].target)
    print('selector',info)
    rejected({x.id:x for x in hist+stress})
    scores(hist,stress,known);further();original(hist,known)
