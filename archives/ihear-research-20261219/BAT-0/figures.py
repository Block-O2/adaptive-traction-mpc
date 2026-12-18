"""Static Chinese plots for the Markdown report."""
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.lines import Line2D
from search import *
from reduce import get,pd
for f in ['msyh','msyhbd']:
    fm.fontManager.addfont('/mnt/c/Windows/Fonts/'+f+'.ttc')
navy='#163452';teal='#007C77';jade='#75C3AE';clay='#BE4C30';grey='#55728A';blue='#4668AC'
plt.rcParams.update({'font.family':fm.FontProperties(fname='/mnt/c/Windows/Fonts/msyh.ttc').get_name(),
'font.size':10,'axes.spines.top':False,'axes.spines.right':False,'axes.spines.left':False,
'axes.labelcolor':navy,'text.color':navy,'axes.titlecolor':navy,'axes.titleweight':'bold','axes.titlepad':10,
'xtick.color':grey,'ytick.color':grey,'axes.edgecolor':'#B6C8D0','grid.color':'#DFE8EB',
'axes.unicode_minus':False,'legend.frameon':False,'axes.axisbelow':True})
def begin(title,sub,n=2,h=5,w=11.6):
    fig,axs=plt.subplots(1,n,figsize=(w,h),squeeze=False)
    fig.subplots_adjust(left=.08,right=.975,bottom=.15,top=.76,wspace=.26)
    fig.text(.035,.925,title,size=16,weight='bold')
    fig.text(.035,.85,sub,color=grey)
    for ax in axs[0]:
        ax.grid(axis='y');ax.tick_params(length=0,pad=6)
    return fig,axs[0]
def export(fig,name):
    fig.savefig('figures/'+name+'.png',dpi=155,bbox_inches='tight',pad_inches=.19)
    plt.close(fig)
def path(b,i,t=None):
    if t is None:t=np.linspace(0,b.end[i],401)
    return np.rad2deg(b.eval(np.full(len(t),i,int),t)[0])
def trajectories():
    hist,_,known=inputs()
    fig,axs=begin('完整轨迹保留两种到达顺序','合同 B   /   每条线是一条整阶段参考。灰线为通过离线复核的新候选，虚线为 D v4，绿线为固定搜索，方块为静止终点。')
    legal=get('integration')
    for ax,k,label in zip(axs,[9,69],['去程  ·  #9　共同到达','返程  ·  #69　膝先到后保持']):
        x=hist[k];e=plan(x,'B',True)
        for g in e.groups:
            if g.lane=='inc':continue
            rows=legal[(legal.id==str(k))&(legal.lane==g.lane)&legal.legal]
            for j in rows.local:ax.plot(*path(g.b,j).T,color=grey,alpha=.24,lw=1)
        q=path(e.chosen.group.b,e.chosen.j)
        ax.plot(*q.T,color=teal,lw=2.6)
        ax.plot(*path(Batch(x,s=known[str(k)]['s']),0).T,color=clay,ls='--',lw=1.7)
        ax.scatter(*q[0],color=navy,zorder=4);ax.scatter(*q[-1],marker='s',color=teal,zorder=4)
        ax.set(xlabel='髋角 (°)',ylabel='膝角 (°)',xlim=(0,126),ylim=(0,126));ax.set_title(label,loc='left')
    export(fig,'paths')
    fig,ax=plt.subplots(3,2,figsize=(11.4,7.3),sharex='col',gridspec_kw={'width_ratios':[2.1,1]})
    fig.subplots_adjust(left=.105,right=.97,bottom=.095,top=.81,wspace=.22,hspace=.17)
    fig.text(.035,.938,'返程 #69　膝静止后，髋继续运动约 3.34 秒',size=16,weight='bold')
    fig.text(.035,.885,'合同 B   /   左列为完整参考，右列放大首段。两条竖线分别标记 50 ms 残差切换和 100 ms 前缀结束。',color=grey)
    for col,(end,scale) in enumerate([(e.chosen.s.duration_s,1.),(.15,1000.)]):
        t=np.linspace(0,end,2001)
        jets=e.chosen.group.b.eval(np.full(len(t),e.chosen.j),t)
        for r,unit in enumerate(['位置 (°)','速度 (°/s)','加速度 (°/s²)']):
            a=ax[r,col]
            a.grid(axis='y');a.tick_params(length=0)
            if col==0:
                a.set_ylabel(unit);a.axvspan(3.24921875,end,color='#E4F3EF')
            else:
                for t0 in [50,100]:a.axvline(t0,color=grey,lw=1,ls=':')
            for j,color in enumerate([teal,clay]):
                a.plot(t*scale,np.rad2deg(jets[r][:,j]),lw=2,color=color,label=['髋','膝'][j])
            a.set_xlim(0,end*scale)
        ax[-1,col].set_xlabel(['时间 (s)','时间 (ms)'][col])
    ax[0,0].legend(ncol=2,loc='upper right');ax[0,0].text(4.75,58,'膝保持',color=teal)
    export(fig,'jets')
def costs():
    s=get('comparisons');s=s[(s.group=='D')&(s.contract=='A')]
    fig,(ax,b)=begin('历史目标下的成本与选优遗憾','合同 A   /   117 个同拍状态，均为剩余阶段的预测成本。#58 开始返程，阶段切换处不连线。')
    for j,(_,z) in enumerate(s.groupby('phase')):
        for key,label,color,style in [('inc','原后缀',grey,':'),('dv4','D v4',clay,'--'),('fixed','固定搜索',teal,'-')]:
            ax.plot(z.id.astype(int),z[key],style,color=color,lw=1.85,label=label if j==0 else None)
    ax.set(xlabel='历史请求序号',ylabel='剩余成本 J');ax.legend(loc='upper right')
    ax.set_title('原后缀、历史已选与固定搜索',loc='left')
    b.bar(s.id.astype(int),1000*s.J_minus_dense,color=np.where(s.phase=='OUTBOUND',teal,blue),width=.92)
    b.axvline(57.5,color=grey,ls=':',lw=1);b.set(xlabel='历史请求序号',ylabel='固定减密搜 (千分之一成本单位)')
    b.set_title('相对每轴 33 点密搜的成本差',loc='left')
    for a in [ax,b]:a.set_xticks([0,20,40,58,80,100,116])
    export(fig,'costs')
def feasibility():
    fig,(a,b)=begin('近床时，解析运动可行仍可能被几何筛去','左图为 N.3 的共同尾段密搜，点色只表示名义节点筛选。右图为合同 B 在 117 个历史状态上的固定搜索。')
    part=pd.concat([d[d.id.eq('n3') & d.kind.eq('com')] for d in pd.read_csv('data/dense.csv.gz',dtype={'id':str},usecols=['id','kind','u0','u1','status'],chunksize=40000)])
    for key,color,label in [('geometry','#E6A18E','几何拒绝'),('screened',teal,'节点通过'),('passed',teal,None),('motion',navy,'运动拒绝')]:
        z=part[part.status==key];a.scatter(z.u0,z.u1,c=color,s=10,marker='s',label=label)
    a.scatter(.10022212143607832,0,s=110,edgecolor=navy,facecolor='white',marker='*',zorder=5,label='固定入选')
    a.legend(fontsize=8,loc='upper left',ncol=2,facecolor='white',frameon=True,framealpha=.94,edgecolor='none')
    a.set(xlabel='髋末速 (rad/s)',ylabel='膝末速 (rad/s)');a.set_title('N.3   /   1.400 s 动作域',loc='left')
    w=get('candidates');w=w[(w.group=='D')&(w.contract=='B')]
    counts=w.status.value_counts();v=[counts[k] for k in ['screened','passed','intersection','geometry','hull','motion']]
    labels=['通过初筛，未入选复核','连续复核通过','共同尾段无可用时长','几何拒绝','独立时长不可表示','双轴停后重启']
    b.barh(range(6),v,color=[grey,teal,clay,clay,clay,clay],height=.54)
    for i,(n,l) in enumerate(zip(v,labels)):
        b.text(n*1.17,i,str(n),va='center',weight='bold');b.text(1,i-.34,l,va='bottom',fontsize=9)
    b.set(xscale='log',xlim=(1,18000),ylim=(5.6,-.95),yticks=[],xlabel='候选条次（对数轴）')
    b.grid(axis='x');b.set_title('5,849 条候选的首个结果',loc='left')
    export(fig,'domain')
def timing():
    f,(a,b)=begin('全流程计时涵盖失败和边界状态','合同 B   /   单核预热后交错 1,320 次。左图显示模块分位数，细化耗时已分摊到模块。右图显示完整调用的经验超越率。')
    z=get('latency');z=z[z.scope=='all'].set_index('stage').loc['input':'serialize']
    labels='输入及截取 动作域 格点 时长 构造 运动界 多项式 求积与力学 几何初筛 连续复核 组装 排序 序列化'.split()
    i=np.arange(len(z))
    a.barh(i,z['median'],color=teal,height=.57,label='中位数')
    a.scatter(z.p95,i,s=18,color=clay,label='p95',zorder=4)
    a.set(yticks=i,yticklabels=labels,xlabel='耗时 (ms)',xlim=(0,2.05));a.invert_yaxis();a.tick_params(labelsize=8)
    a.legend(loc='upper right',fontsize=9);a.grid(False);a.grid(axis='x')
    a.set_title('各模块耗时',loc='left')
    w=get('timings');t=np.sort(w[w.rep>=0].outer.to_numpy())
    b.step(t,100*(len(t)-np.arange(len(t)))/len(t),where='pre',color=teal,lw=2)
    for n,tag,y in [(np.percentile(t,95),'p95',9),(np.percentile(t,99),'p99',1.85),(max(t),'最大',.17)]:
        b.text(n,y,f'{tag}  {n:.2f}',ha='center',fontsize=9,color=navy)
    b.axvline(25,color=clay,ls='--');b.text(24.5,18,'25 ms',ha='right',color=clay)
    b.set(xlim=(0,26),yscale='log',xlabel='完整墙钟 (ms)',ylabel='耗时至少达到该值的比例 (%)')
    b.set_title('长尾与 25 ms 门槛',loc='left')
    export(f,'timing')
if __name__=='__main__':
    trajectories();costs();feasibility();timing()
