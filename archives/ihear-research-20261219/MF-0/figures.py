from core import *
import matplotlib.pyplot as plt
from matplotlib import font_manager as fonts
for s in ['msyh','msyhbd']:fonts.fontManager.addfont('/mnt/c/Windows/Fonts/'+s+'.ttc')
plt.rcParams.update({'font.family':fonts.FontProperties(fname='/mnt/c/Windows/Fonts/msyh.ttc').get_name(),'font.size':10,'axes.spines.right':False,'axes.spines.top':False,'axes.edgecolor':'#a0afbd','axes.labelcolor':'#263f56','axes.titleweight':'bold','text.color':'#19344d','ytick.color':'#344e64','xtick.color':'#344e64','axes.unicode_minus':False})
D=Path('figures');D.mkdir(exist_ok=True)
cols={'native':'#152e4a','G0':'#9c4664','L0':'#e28925','L1':'#008880','Full':'#4361bd','M0':'#71469c','LUT':'#8296ac'}
def savefig(name):
 plt.savefig(D/(name+'.png'),dpi=157,bbox_inches='tight',facecolor='white')
 plt.close()
get=lambda n:pd.read_csv(out/(n+'.csv'))
f=np.load(out/'fields.npz')
g=np.load(out/'point_masks.npz')
fig,axs=plt.subplots(2,3,figsize=(11,6.4),sharex=True,sharey=True,layout='constrained')
for j,(who,name) in enumerate([('S0','名义 S0'),('P09','复合短轻 P09'),('P10','复合长重 P10')]):
 y=f[who+'_L0'];F=norm(y[:,:,:2]);M=abs(y[:,:,2]);coords=f['degrees']
 for i,z in enumerate((F,M)):
  ax=axs[i,j];im=ax.imshow(z.T,extent=(5,120,10,120),origin='lower',cmap=['viridis','magma'][i],vmin=0,vmax=[130,20][i],aspect='auto')
  ax.contour(coords[:,:,0],coords[:,:,1],F,levels=[np.percentile(F,10)],colors='white',linewidths=1.5)
  ax.contourf(coords[:,:,0],coords[:,:,1],g[who].astype(float),levels=[-.1,.5],colors=['#e0e8eb'],alpha=.79)
  if i==0:ax.set_title(name)
  if not j:ax.set_ylabel('膝角 (°)')
  if i==1:ax.set_xlabel('髋角 (°)')
  ax.set_xticks([5,30,60,90,120]);ax.set_yticks([10,30,60,90,120])
  if j==2:fig.colorbar(im,ax=axs[i,:],label=['合力 (N)','力矩 (N·m)'][i],shrink=.9,pad=.015)
savefig('fields')
fig,axs=plt.subplots(1,2,figsize=(10.8,3.9),layout='constrained')
t=get('deltas');t=t[(t.phase=='TASK')].drop_duplicates(['base','arm'])
for ax,d,title in zip(axs,['W1','P5'],['同长 B / H150','变时长 C2 / 受力优化臂']):
 u=t[t.design==d]
 for k,marker in zip(['G0','L0','L1'],['o','s','+']):
  ax.scatter(u.native_F,u['actual_'+k+'_F'],color=cols[k],s=40 if k!='L1' else 70,marker=marker,label=k,alpha=.9,facecolors='none' if k=='L0' else None)
 ax.plot([-2.6,1.2],[-2.6,1.2],lw=1,color='#879caf',ls='--')
 ax.axhline(0,c='#9aaebc',lw=.8);ax.axvline(0,c='#9aaebc',lw=.8)
 ax.set(xlim=(-2.6,1.2),ylim=(-2.6,1.2),xlabel='实测均力差 (N)',ylabel='事后模型均力差 (N)',title=title)
 ax.axvspan(-.25,.25,alpha=.12,color='gray',zorder=-1)
 ax.legend(loc='lower right',frameon=False)
savefig('tasks')
b=get('fork_summary')
s=get('signals')
fig,axs=plt.subplots(1,3,figsize=(12.4,3.6),layout='constrained')
ax=axs[0]
for k in KINDS:
 z=b[(b.family=='multi')&(b.model==k)&(b.threshold==.05)]
 ax.plot(z.ms,z.hit*100,'o-',color=cols[k],label=k,lw=2,ms=4)
ax.set(title='多臂分叉 · 67 个根',ylabel='根均方向正确率 (%)',xticks=[50,100,250,500],ylim=(0,105))
ax.axhline(50,color='#9ba9b3',ls='--',lw=1)
ax.legend(frameon=False,ncol=2,loc='lower right',fontsize=8)
for ax,group,title in zip(axs[1:],['p080','p133'],['等推进 · 反弹','等推进 · 持续降低']):
 u=s[s.group==('sci_effect_native_C3_1/'+group)]
 ax.axhline(0,c='#aaa',lw=1)
 for k in ['native','L0','L1','Full']:
  ax.plot(u.ms,u[k],marker='o' if k=='native' else '.',ls='-' if k=='native' else '--',color=cols[k],lw=2.2 if k=='native' else 1.5,label='实测' if k=='native' else k)
 ax.set(title=title+'  '+group,xticks=[50,100,250,500],ylabel='累计窗均力差 (N)')
 ax.legend(frameon=False,ncol=2,loc='upper left' if group=='p080' else 'lower left',fontsize=8)
for ax in axs:ax.set_xlabel('从干预开始的窗口 (ms)')
savefig('forks')
fig,ax=plt.subplots(1,2,figsize=(10,3.5),layout='constrained')
s=get('timing')
for a,n in zip(ax,[125,180]):
 keys=['G0','L0','LUT','L1','Full','M0']
 u=s[s.n==n].set_index('model').loc[keys]
 a.barh(keys,u.median_us,color=[cols[k] for k in keys],height=.59)
 a.scatter(u.p95_us,keys,color='#142a43',s=19,label='p95')
 for i,v in enumerate(u.median_us):a.text(v-1,i,f'{v:.1f}',color='white',ha='right',va='center',size=9)
 a.set(xlim=(0,78),xlabel='每批耗时 (μs)',title=f'{n//5} 个候选 × 5 节点')
 a.invert_yaxis();a.legend(loc='upper right',frameon=False)
savefig('cost')

