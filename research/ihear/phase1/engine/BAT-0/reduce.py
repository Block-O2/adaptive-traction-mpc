"""Tabulate both contracts without pooling their costs."""
from pathlib import Path
import numpy as np,pandas as pd
D=Path('data')
def get(f):return pd.read_csv(D/(f+'.csv'),dtype={'id':str},low_memory=False,float_precision='round_trip')
def put(f,df):
    df.to_csv(D/(f+'.csv'),index=False)
def run():
    s=get('states');c=get('choices');m=get('parity');w=get('candidates')
    s['gain']=s.inc-s.dense
    s['material']=s.matched&(s.gain>=np.maximum(.001,.001*abs(s.inc)))
    s['retention']=(s.inc-s.fixed.fillna(s.inc))/s.gain.where(s.material)
    s['D_retention']=(s.inc-s.dv4)/s.gain.where(s.material)
    for metric in ['J','JF','JM','time','a2','j2','angle_a_rms','jerk_rms','Ja','Jj','rem','force_mean']:
        z=c.pivot(index=['contract','id'],columns='role',values=metric)
        for role in ['dv4','inc','dense']:
            arr=(z.fixed-z[role]).rename(metric+'_minus_'+role)
            s=s.join(arr,on=['contract','id'])
    put('comparisons',s)
    summary=[];diff=[]
    for contract in ['A','B']:
        f=s[(s.contract==contract)&s.matched]
        for label,g in [('all',f),*list(f.groupby('phase'))]:
            h=g[g.material]
            summary.append(dict(contract=contract,phase=label,N=len(g),fresh=g.new.count(),
                held=g.inc.count(),only_inc=(g.new.isna()&g.inc.notna()).sum(),success=g.fixed.count(),
                dense_new=g.dense_new.count(),missing=(g.new.isna()&g.dense_new.notna()).sum(),
                material=len(h),baseline_gain=h.gain.sum(),fixed_gain=(h.inc-h.fixed.fillna(h.inc)).sum(),
                D_gain=(h.inc-h.dv4).sum(),retained=(h.inc-h.fixed.fillna(h.inc)).sum()/h.gain.sum(),
                D_retained=(h.inc-h.dv4).sum()/h.gain.sum(),median=h.retention.median(),min=h.retention.min(),
                better=(g.fixed+1e-9<g.dv4).sum(),worse=(g.fixed>g.dv4+1e-9).sum()))
        for f0,ds in [('matched',f),('material',f[f.material])]:
            for col in f.filter(like='_minus_'):
                a=ds[col].dropna()
                diff.append(dict(contract=contract,sample=f0,field=col,n=len(a),mean=a.mean(),
                           median=a.median(),p95=a.quantile(.95),max=a.max(),min=a.min(),maxabs=abs(a).max()))
    print(pd.DataFrame(summary).round(6).to_string(index=False))
    put('summary',pd.DataFrame(summary));put('deltas',pd.DataFrame(diff))
    print('errors',m.filter(like='error').abs().max())
    print('failed new or match',s[(~s.matched)|(s.new.isna())][['id','contract','domain','held_status','history_status','new','inc','dense_new']].to_string(index=False))
    print('worst regret',s[s.matched].nlargest(7,'J_minus_dense')[['id','contract','fixed','dv4','dense','J_minus_dense']].to_string(index=False))
    print(w.groupby(['group','contract','status']).size())
    print('shift',c[c.group=='D'].groupby(['contract','role']).shift_ok.agg(['size','sum']))
    print('selected',c[c.role=='fixed'].groupby(['group','contract','lane','kind']).size())
    print('integration')
    a=get('integration');a=a[a.id.str.isnumeric()&a.legal]
    for n in (8,16):
        for key in ('JF','JM','J'):
            b=abs(a[key+str(n)]-a[key+'48'])
            print(n,key,len(b),b.median(),b.quantile(.95),b.max())
    r=get('ranks');r=r[r.id.str.isnumeric()]
    print(r.describe().T[['mean','50%','max']].assign(total=r.drop(columns=['id']).sum()).to_string())
    print(get('choices').query('contract=="B" and group=="D" and role=="fixed"')[['jump','time','Fpeak','Mpeak']].describe())
if __name__=='__main__':run()
