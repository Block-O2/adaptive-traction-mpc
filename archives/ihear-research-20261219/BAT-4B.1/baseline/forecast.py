"""Compare each physical segment with its two-command check, never use as a controller."""
from evidence import source_for
from boot import *
def load(p,n):return json.loads((p/(n+'.json')).read_bytes())
def quant(z):
    return dict(zip(['min','p50','p95','p99','max'],map(float,np.percentile(z,[0,50,95,99,100]))))
def run(tag):
    d=source_for(tag)
    x=np.load(d/'physical.npy');y=np.load(d/'prediction.npz')['data']
    r=load(d,'D_RESULT');n=r['ticks'];m=r['m']
    assert r['status']=='COMPLETE' and x.shape==(20*n+1,37) and y.shape[:2]==(n,2)
    aj=load(d,'prewrite')
    g=lab.pred.envp.margins(x[:,25:27])
    names=list(g);true=np.array(list(g.values())).T
    assert true.shape==(len(x),5) and y.shape[2]==22
    assert np.isfinite(true).all() and np.isfinite(y).all()
    h=load(d,'D_TRACE')
    assert len(h)==n+1
    raw=[];parts=[]
    for k in range(n):
        begin=k*20;e=begin+m;t=e+20
        for seg,lo,hi in [('remaining',begin,e),('proposed',e,t),('guard',e,t)]:
            if hi>=len(x):continue # no terminal extrapolation
            sl=slice(lo,hi+1)
            low=true[sl].min(0)
            if seg=='guard':
                a=aj[k]
                assert a['time']==x[e,0] and a['written']
                q=np.array(a['predicted_q']);v=np.array(a['predicted_v']);acc=np.array(a['predicted_a'])
                w=np.array(a['predicted_wrench'])
                gap=np.array([a['min_sampled_gap_m'][i] for i in names]);bound=gap
            else:
                a=y[k,int(seg=='proposed')];q=a[:2];v=a[2:4];acc=a[4:6];w=a[6:12];gap=a[12:17];bound=a[17:22]
            assert np.min(bound)>=0 and np.all(x[lo+1:hi+1,1]==x[lo+1,1])
            avg=(x[hi,27:29]-x[lo,27:29])/((hi-lo)*.00025)
            row=dict(tag=tag,k=k,phase=h[k]['phase'],segment=seg,lo=lo,hi=hi,
              receipt=int(x[lo+1,1]),s=x[lo,0]-x[0,0],
              q_deg=np.max(np.abs(np.degrees(q-x[hi,25:27]))),
              v_deg_s=np.max(np.abs(np.degrees(v-x[hi,27:29]))),
              a_mean_deg_s2=np.max(np.abs(np.degrees(acc-avg))),
              a_end_deg_s2=np.max(np.abs(np.degrees(acc-x[hi,29:31]))),
              force_N=np.linalg.norm(w[:3]-x[hi,31:34]),moment_Nm=np.linalg.norm(w[3:]-x[hi,34:37]),
              above_force_N=np.max(np.linalg.norm(x[sl,31:34],axis=1))-np.linalg.norm(w[:3]),
              min_calibrated_mm=min(low)*1e3,min_physical_mm=x[sl,2:7].min()*1e3,
              optimistic_gap_mm=np.max(gap-low)*1e3,optimistic_bound_mm=np.max(bound-low)*1e3)
            raw.append(row)
            for i,name in enumerate(names):
                parts.append(dict(tag=tag,k=k,phase=h[k]['phase'],segment=seg,name=name,
                        actual_mm=low[i]*1e3,pred_min_mm=gap[i]*1e3,pred_bound_mm=bound[i]*1e3,
                        over_mm=(bound[i]-low[i])*1e3))
    table(tag+'_segments.csv',raw);table(tag+'_gap.csv',parts)
    np.savez_compressed(out/(tag+'_truth.npz'),gaps=true,names=names)
    for s in ('remaining','proposed','guard'):
        a=[r for r in raw if r['segment']==s]
        for col in list(a[0])[8:]:
            z=np.array([w[col] for w in a]);i=int(np.argmax(z))
            rows.append(dict(tag=tag,segment=s,metric=col,n=len(z),**quant(z),max_k=a[i]['k']))
        for name in names:
            b=[i for i in parts if i['segment']==s and i['name']==name]
            z=np.array([v['over_mm'] for v in b]);i=int(np.argmax(z))
            gaps.append(dict(tag=tag,segment=s,name=name,n=len(z),**quant(z),
                 positive=np.sum(z>0),large=np.sum(z>1e-6),max_k=b[i]['k'],mintrue=min(r['actual_mm'] for r in b),
                 minbound=min(r['pred_bound_mm'] for r in b),negative_true=sum(r['actual_mm']<0 for r in b)))
    print(tag,len(x),min(true[:,1]),max(float(x['optimistic_bound_mm']) for x in raw))
if __name__=='__main__':
    fixed();rows=[];gaps=[]
    for t in sys.argv[1:]:run(t)
    table('errors.csv',rows);table('gaps.csv',gaps)
