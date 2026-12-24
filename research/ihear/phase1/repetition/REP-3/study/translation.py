"""Separate loss of preferred reference from wrench-prediction error on delivered motion."""
from common3 import *
def predict(jets,T):
    q,v,a=np.split(jets,3,axis=1)
    W=m.allocate(q,sum(m.terms(q,v,a).values()))
    return wr_metrics(W,T)
def decomposition():
    rows_out=[]
    allowed=['JF','JM','Favg','Fmax','Mmax']
    for r in read('checks/sessions.json'):
        if not r['verified']:continue
        tag=r['tag']; d=Data(tag)
        z,y,cut=source(d,3)
        T=cut[1]*.005; t=np.arange(cut[1]*20+1)*DT
        target=np.load(d.raw/'source3.npz')['target'] if tag!='D0' else y[:cut[1]+1]
        U=(len(target)-1)*.005
        raw=predict(sh.evaluate(target,U,np.arange(20*(len(target)-1)+1)*DT),U)
        approved=predict(sh.evaluate(y[:cut[1]+1],T,t),T)
        actual_state=predict(z[:len(t),25:31],T)
        phys=wr_metrics(z[:len(t),31:],T)
        row=dict(tag=tag,T=T)
        for name,item in zip(['target','approved','state','measured'],[raw,approved,actual_state,phys]):
            for k in allowed:row[name+'_'+k]=item[k]
        rows_out.append(row)
    base=next(x for x in rows_out if x['tag']=='D0')
    for v in rows_out:
        for k in allowed:
            est=[v[name+'_'+k]-base[name+'_'+k] for name in ('target','approved','state','measured')]
            for key,x in zip(('preference','implementation','tracking','wrench_gap'),np.diff([0]+est)):
                v[key+'_d'+k]=x
            v['d'+k]=est[-1]
    save('translation',rows_out)
if __name__=='__main__':decomposition()
