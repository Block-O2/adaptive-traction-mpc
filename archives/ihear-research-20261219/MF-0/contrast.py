"""Compare the ranking of the first committed segment to realized later ordering.
No predicted residual or force is integrated outside the first segment."""
from core import *
from itertools import combinations
get=lambda n:pd.read_csv(out/(n+'.csv'))
df=get('fork_windows')
rows=[]
for (fam,group,root),d in df[~df.family.isin(['P2','P3','P31'])].groupby(['family','group','root']):
 initial=d[d.ms==50].set_index('arm')
 final=d[d.ms==500].drop_duplicates('response').set_index('arm')
 for i,j in combinations(final.index,2):
  f=final.native[j]-final.native[i]
  if abs(f)<.05:continue
  h=initial.native[j]-initial.native[i]
  row=dict(family=fam,group=group,root=root,base=i,arm=j,d50=h,d500=f,material50=abs(h)>=.05)
  for k in ['native','decision_G0','decision_L0','decision_L1','decision_Full','decision_M0']:
   hit,reg=win(f,initial[k][j]-initial[k][i])
   row[k]=hit;row[k+'_regret']=reg
  rows.append(row)
save('early_to_late',rows)
for family in [['forks','grid_forks'],['effects'],['cross_forks']]:
 s=pd.DataFrame(rows);s=s[s.family.isin(family)]
 for t in [s,s[s.material50]]:
  u=t.groupby('root').mean(numeric_only=True)
  print(family,len(t),len(u),u.mean().round(4).to_dict())
p=get('phase')
native=p[(p.channel=='native')&(p.id.isin(p[p.channel=='refresh_M0'].id))]
print('M0 matched',native.groupby('phase')[['F','JF','M','JM']].mean().round(4))
t=get('signals')
for z in ['Fmin','C3','changed']:
 a=t[(t['compare']==z)&(t.family.isin(['forks','effects']))].pivot(index='root',columns='ms',values='native')
 for cut in [0,.05]:
  m=a[(a[50]<-cut)&(a[500].abs()>=cut)]
  print(z,cut,len(m),sum(m[500]>0))
print(t[(t.family=='effects')&(t.ms==500)][['native','L0','L1','Full','issued_L1','issued_Full']].round(3))
print(get('links').drop_duplicates(['base','arm']).shape)
print('L0 on phase by direction')
y=p.pivot(index=['id','phase'],columns='channel',values='JF')
print((y.actual_L1-y.actual_L0).groupby('phase').agg(['min','median','max']))
print(get('motion').query('phase=="TASK"').sort_values('min_signed_model').head(1).T)

