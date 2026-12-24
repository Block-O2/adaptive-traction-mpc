from core import *
from itertools import combinations
def get(n):return pd.read_csv(out/(n+'.csv'))
def group(label):
 if label.startswith('P5'):return 'B_P5' if 'comparison' in label else 'P5'
 if label.startswith('H150'):return 'W1'
 return label.split()[0] if label.startswith(('P3','P4','B19')) else 'historical_D'
def rowdata(d,p):
 hit,reg=win(d,p)
 return dict(delta=d,pred=p,ae=abs(d-p),hit=hit,regret=reg,gap=abs(d),arm_better=float(d<0))
def task():
 p=get('phase');a=p.set_index(['id','phase','channel']).to_dict('index')
 links=get('links');marks=[];ranks=[]
 for r in links.itertuples():
  for phase in ['OUTBOUND','HOLD','RETURN','MOVE','TASK']:
   L=lambda i,k:a[i,phase,k]
   base=L(r.base,'native');arm=L(r.arm,'native')
   detail=dict(label=r.label,design=group(r.label),case=r.case,base=r.base,arm=r.arm,phase=phase)
   dt=arm['T']-base['T'];mt=(arm['T']+base['T'])/2
   row={**detail,'dT':dt}
   for k in p.channel.unique():
    if (r.base,phase,k) not in a or (r.arm,phase,k) not in a:continue
    y=L(r.arm,k);x=L(r.base,k)
    for n in ['JF','F','JM','M']:row[k+'_'+n]=y[n]-x[n]
    row[k+'_time']=dt*(x['F']+y['F'])/2;row[k+'_mean']=mt*(y['F']-x['F'])
    assert abs(row[k+'_time']+row[k+'_mean']-row[k+'_JF'])<1e-8
   marks.append(row)
   for metric in ['F','JF']:
    d=row['native_'+metric];threshold=.25 if metric=='F' else max(.5,.005*base['JF'])
    for k in [*p.channel.unique(),'time','pickArm','pickBase']:
     if k=='native':continue
     if k=='time':pred=dt if metric=='JF' else 0.
     elif k in ['pickArm','pickBase']:pred=-1. if k=='pickArm' else 1.
     elif k+'_'+metric in row:pred=row[k+'_'+metric]
     else:continue
     rank=rowdata(d,pred)
     if k in ('time','pickArm','pickBase'):rank['ae']=np.nan
     ranks.append(dict(**detail,metric=metric,model=k,material=abs(d)>=threshold,**rank))
 save('deltas',marks);save('task_rank',ranks)
 df=pd.DataFrame(ranks).drop_duplicates(['base','arm','phase','metric','model'])
 rows=[]
 for names,z in df.groupby(['design','phase','metric','model']):
  y=z[z.material]
  by=y.groupby('case')[['ae','hit','regret','gap','arm_better']].mean()
  rows.append(dict(zip(['design','phase','metric','model'],names),total=len(z),kept=len(y),people=len(by),hits=y.hit.sum(),**by.mean().to_dict(),regret_sum=y.regret.sum(),relative=by.regret.sum()/by.gap.sum() if len(by) else np.nan))
 save('task_summary',rows)
 p.groupby(['phase','channel'])[['maeF','maeM','rmseF','biasF','JerrF','vector_maeF']].mean().to_csv(out/'accuracy.csv')
 print(pd.DataFrame(rows).query('design in ["W1","P5"] and phase=="TASK" and metric=="F"')[['design','model','kept','people','hit','ae','relative','arm_better']].round(3).to_string(index=False))
def fork():
 x=get('fork_windows')
 assert x.groupby(['family','group']).root.nunique().max()==1
 assert get('fork_checks').query('source=="P2"').groupby('case').history.nunique().max()==1
 models=KINDS+['issued_'+k for k in KINDS]+['decision_'+k for k in KINDS+['M0']]
 pairs=[];best=[];signals=[]
 for (fam,g,r,h),t in x.groupby(['family','group','root','ms']):
  meta=dict(family=fam,group=g,root=r,case=t['case'].iloc[0],ms=h,phase=t.phase.iloc[0])
  arms=t.set_index('arm')
  for lo,hi in [('C2','Fmin'),('C2','C3'),('base','changed')]:
   if lo not in arms.index or hi not in arms.index:continue
   delta=arms.loc[hi,t.select_dtypes('number').columns]-arms.loc[lo,t.select_dtypes('number').columns]
   row={k:delta[k] for k in delta.index if k!='ms'}
   signals.append(dict(**meta,compare=hi,**row))
  t=t.drop_duplicates('response')
  for k in models+['tie']:
   if k!='tie' and t[k].isna().any():continue
   pred=t[k] if k!='tie' else t.native*0
   selected=t.loc[abs(pred-pred.min())<1e-8]
   best.append(dict(**meta,model=k,n=len(t),span=t.native.max()-t.native.min(),selection='|'.join(selected.arm),best=t.loc[t.native.idxmin(),'arm'],regret=selected.native.mean()-t.native.min()))
   for i,j in combinations(t.index,2):
    d=t.native[j]-t.native[i];p=pred[j]-pred[i]
    pairs.append(dict(**meta,base=t.arm[i],arm=t.arm[j],model=k,**rowdata(d,p)))
 save('fork_pairs',pairs);save('fork_best',best);save('signals',signals)
 rows=[];s=pd.DataFrame(pairs);b=pd.DataFrame(best)
 for fam,sl in list(s.groupby('family'))+[('multi',s[s.family.isin(['forks','grid_forks'])])]:
  for (h,k),y in sl.groupby(['ms','model']):
   for threshold in [.05,.25]:
    f=y[y.gap>=threshold]
    by=f.groupby('root')[['hit','regret','ae','gap']].mean()
    bb=b[(b.ms==h)&(b.model==k)&(b.family.isin(['forks','grid_forks']) if fam=='multi' else (b.family==fam))&(b.span>=threshold)].groupby('root').regret.mean()
    rows.append(dict(family=fam,ms=h,model=k,threshold=threshold,roots=len(by),retained=len(f),total=len(y),**by.mean().to_dict(),relative=by.regret.sum()/by.gap.sum() if len(by) else np.nan,best_regret=bb.mean(),max_regret=bb.max()))
 save('fork_summary',rows)
 print(pd.DataFrame(rows).query('family=="multi" and threshold==0.05 and ms in [50,500]')[['ms','model','roots','retained','total','hit','ae','relative','best_regret']].round(3).to_string(index=False))
task()
fork()

