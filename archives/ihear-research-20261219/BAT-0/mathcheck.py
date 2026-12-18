"""Independent polynomial extrema, direct inequalities and exact suffix tests."""
from world import *
from domain import intervals,first,one,bounds,grid,solve_times
from path import Batch,assemble,motion_mask,suffix
from score import continuous,GL
from search import plan
from numpy.polynomial import Polynomial as P
from math import comb
from exact_runtime_reference import derivative,eval_poly,exact_plan_state
import pandas as pd
rng=np.random.default_rng(20261214)

def extrema(p):
    x=[0.,1.]+[r.real for r in p.deriv().roots() if abs(r.imag)<1e-9 and 0<r.real<1]
    y=p(np.array(x))
    return min(y),max(y)
def tail(u,c):
    z=P([0.,1.])
    return sum(y*comb(5,k)*z**k*(1-z)**(5-k) for k,y in enumerate([u,u,c,c,0,0]))
def tails():
    n=100000
    u=rng.random(n);u[:100]=0
    d=10**rng.uniform(-4,1,n);t=10**rng.uniform(-3,2,n)
    l,r=intervals(d,u,1.,1.)
    c=3*d/t-u
    actual=(c>=0)&(c<=1)&(5*np.maximum(abs(c-u),c)<=t)
    assert np.array_equal(actual,((l<=t[:,None])&(t[:,None]<=r)).any(1))
    assert np.array_equal(np.isfinite(l).any(1),d>=1.25*u*u)
    assert not np.isfinite(l[:,1]).any()
    assert first(*intervals(0,0,1,1))==0
    assert np.isnan(first(*intervals(0,1,1,1)))
    assert first(*intervals(1.25,1,1,1))==2.5
    assert np.isnan(first(*intervals(-1,0,1,1)))
    assert np.isnan(first(*intervals(1,1,1,1)))
    rows=[]
    for k in range(2501):
        u,c,T=(1.,.5,2.) if not k else (*rng.uniform([0,0],[1,1.6]),rng.uniform(.05,6))
        v=tail(u,c);a=v.deriv()/T
        lo,hi=extrema(v);al,ah=extrema(a);amax=max(-al,ah)
        d=T*(c+u)/3
        assert abs(v.integ()(1)*T-d)<1e-12
        assert abs(v(0)-u)+abs(v(1))+abs(a(0))+abs(a(1))<1e-10
        hull=c<=1 and 5*max(abs(c-u),c)<=T
        truth=lo>=-1e-11 and hi<=1+1e-11 and amax<=1+1e-11
        assert not hull or truth
        rows.append(dict(u=u,c=c,T=T,d=d,hull=hull,truth=truth,empty=d<1.25*u*u,
            peak_a=amax,peak_v=hi,bound_a=5*max(abs(c-u),c)/T))
    df=pd.DataFrame(rows);df.to_csv(OUT/'conservative.csv',index=False)
    assert df.iloc[0].truth and df.iloc[0]['empty']
    return dict(direct=n,poly=len(df),truth=int(df.truth.sum()),false_reject=int((~df.hull&df.truth).sum()),
        false_empty=int((df['empty']&df.truth).sum()))
def prefixes():
    assert one(F(0),0,0,1,1)[0]==(0.,0.)
    for v,a in [(1,.2),(0,-.2),(0,1.1),(-1,0)]:
        assert one(F(1),v,a,1,1)[0] is None
    total=0
    for _ in range(550):
        v,a=rng.uniform([0,-1],[1,1]);D=10**rng.uniform(-4,.4)
        box,_=one(F(D),v,a,1.,1.)
        pts=[0.,1.,v,*rng.random(5)]
        if box:pts.extend([*box,sum(box)/2,*[n for n in (box[0]-1.e-7,box[1]+1.e-7) if 0<n<1]])
        for u in pts:
            vel=P([v,H*a,3*(u-v)-2*H*a,2*(v-u)+H*a])
            acc=vel.deriv()/H
            delta=H*vel.integ()(1)
            assert abs(delta-H*(v+u)/2-H*H*a/12)<1e-14
            assert abs(vel(1)-u)+abs(acc(1))+abs(acc(0)-a)<1e-12
            lo,hi=extrema(vel);al,ah=extrema(acc)
            true=min(lo,1-hi,1+al,1-ah,D-delta-1.25*u*u)>=-1e-12
            assert true==(box is not None and box[0]<=u<=box[1]),(D,v,a,u,box)
            total+=1
    return total

def exact_jets(s):
    ends=[]
    for p in s.plan.pieces:
        h=piece_time(p)
        def at(t):
            return [[eval_poly(derivative(c,m),F(t))/h**m for c in p.coefficients] for m in range(3)]
        if ends:assert ends[-1]==at(0)
        ends.append(at(1))
    assert not any(sum(ends[-1][1:],[]))
    expected=list(map(F,abs(s.candidate.q_waypoint_rad-s.coordinates.start)))
    assert ends[-1][0]==expected,(ends[-1][0],expected)
def checks():
    d=tails();d['prefix']=prefixes()
    hist,stress,known=inputs()
    model_err=0.
    for x in hist:
        if x.held is not None:
            s,why=suffix(x)
            assert s and s.digest==known[x.id]['inc'].digest and agrees(s,x)
            assert exact_plan_state(x.held.plan,x.elapsed)==exact_plan_state(s.plan,0.)
            exact_jets(s)
        model_err=max(model_err,np.max(abs(scalar(MODEL,*x.obs)-FULL.calc('Full',*x.obs[:,None,:])[0])))
    assert model_err<1e-9
    d.update(suffixes=sum(x.held is not None for x in hist),max_model_error=model_err)
    # Synthetic, both directions, asynchronous, nonzero a, held, <C remainders.
    from dataclasses import replace
    from score import rescore,quad
    tests=0;worst=np.zeros(3);cases=set()
    for i in [0,58]:
        y=hist[i]
        for held in [-1,0,1]:
            p=y.goal*.55;v=np.array([.11,.13]);a=np.array([.32,-.42])
            if held>=0:p[held]=y.goal[held];v[held]=a[held]=0
            x=replace(y,st=State(p,v,a))
            box,why=bounds(x);assert box is not None
            U=grid(box);T,dd=solve_times(x,U);U=np.vstack([U,U])
            ok=motion_mask(x,U,T,dd)
            b=Batch(x,U[ok],T[ok],dd[ok])
            for j in range(len(b.U)):
                s=assemble(b,j);exact_jets(s)
                assert agrees(s,x) and certify_motion(s,arc.sch,arc.b)['accepted']
                cases.add(int(np.sign(b.T[j,0]-b.T[j,1])))
                ts=np.unique(np.r_[b.edges[j],b.end[j]*.37,H*.61])
                exact=[s.sample(t) for t in ts]
                ref=[np.array([getattr(o,m) for o in exact]) for m in ('q_rad','dq_rad_s','ddq_rad_s2')]
                actual=b.eval([j]*np.ones(len(ts),int),ts)
                worst=np.maximum(worst,[np.max(abs(r-z)) for r,z in zip(ref,actual)])
                if not j:
                    short=Batch(x,s=s.suffix(s.duration_s-.021))
                    ii,t,w=quad(short,16)
                    assert abs(w.sum()-.021)<1e-12 and max(t)<C
                    r=rescore(short,16,x.residual())
                    assert r['farF'][0]==0 and abs(r['JF'][0]-r['nearF'][0])<1e-10
                tests+=1
    assert cases=={-1,0,1} and max(worst)<1e-10
    d.update(synthetic=tests,max_jet_error=worst)
    save('math.json',d);print(d)
if __name__=='__main__':checks()
