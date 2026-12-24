"""Chinese static graphics, measured trajectories versus explicitly labelled reductions."""
from analysis_n import *
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
from matplotlib.ticker import MaxNLocator
for file in ['msyh.ttc','msyhbd.ttc']:
    font=Path('fonts')/file
    if font.exists():fm.fontManager.addfont(str(font))
mpl.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False,'font.size':10.5,
 'axes.spines.right':False,'axes.spines.top':False,'axes.edgecolor':'#aebdc6','axes.titleweight':'bold',
 'axes.titlelocation':'left','axes.labelcolor':'#3d5061','xtick.color':'#455766','ytick.color':'#455766',
 'text.color':'#162e40','axes.titlecolor':'#162e40','legend.frameon':False,'legend.fontsize':9,
 'figure.facecolor':'white','figure.dpi':120,'savefig.dpi':165,'axes.prop_cycle':mpl.cycler(color=['#007d77','#db6a32','#4465b9','#92385b'])})
palette=['#007d77','#d56629','#4668b5']
cn=dict(TASK='整程',OUTBOUND='去程',HOLD='驻留',RETURN='回程')
dark='#203950';gray='#8696a1'
def color(a):
    if a=='H':return '#903d84'
    if str(a).startswith('F'):return palette[SEEDS.index(int(a[1:]))]
    return {'B':'#536572','three09':'#9f4162','R17v':'#8068ab','Mild':'#ae8a1d',
            'Phase':'#398caa','State':'#7b9873'}.get(a,'#92a8b7')
def label(a):return {'three09':'三步09','Phase':'BL2 Phase','State':'BL2 State'}.get(a,a.replace('F','F '))
def grid(n,m,title,sub,h=3.25,w=13.4):
    f,ax=plt.subplots(n,m,figsize=(w,n*h+1.05),squeeze=False)
    f.text(.065,1-.40/(n*h+1.05),title,fontsize=17,weight='bold')
    f.text(.065,1-.72/(n*h+1.05),sub,fontsize=10,color='#526476')
    for a in ax.flat:
        a.set_axisbelow(True)
        a.grid(axis='y',lw=.6,color='#d9e3e8')
        a.tick_params(length=3,width=.6)
    return f,ax
def save(fig,file):
    fig.tight_layout(rect=[.01,0,.995,1-.85/fig.get_figheight()],h_pad=1.9,w_pad=2.)
    fig.savefig(OUT/(file+'.png'))
    plt.close(fig)
def training():
    tr=runs[runs.split=='train'].sort_values(['seed','trial'])
    df=readtable('checkpoints')
    f,ax=grid(3,2,'PPO 闭环训练与确定性复评','归约 · 线为训练最近 24 次滑动均值，点为各次冻结模型在开发三人上的均值。降幅为正表示负担下降。相同结果可能重叠。')
    for s,d in tr.groupby('seed'):
        c=color('F'+str(s))
        for a,k,t in zip(ax.flat,['reward','P0','Q5','gain','return_gain','accepted'],
            ['整程回报','P0 通过率 (%)','Q5 通过率 (%)','JF 降幅 (%)','回程均力降幅 (%)','FAST 准入 (%)']):
            vals=d[k].astype(float)*(100 if k in ['P0','Q5','accepted'] else 1)
            a.plot(d.trial,vals.rolling(24,min_periods=6).mean(),lw=1.55,color=c,label=str(s))
            a.set_title(t)
            if k in ['gain','return_gain','Q5','P0']:
                g=runs[(runs.split=='dev')&(runs.seed==s)].groupby('version')[k].mean()
                a.scatter(g.index,g*(100 if k in ['Q5','P0'] else 1),edgecolors='white',s=34,color=c,zorder=4)
            if k in ['Q5','P0']:a.set_ylim(-3,104)
            a.set_xlabel('种子内训练任务数')
    ax[0,0].legend(ncol=3)
    save(f,'learning')
    f,ax=grid(3,2,'逐版本优化诊断','归约 · 每个点对应一次固定策略采集后的更新。KL 与裁剪率在整批更新后重算，梯度范数为裁剪前小批均值。')
    for s,d in df.groupby('seed'):
        for a,k,t in zip(ax.flat,['final_kl','final_clip','actor_grad','ev_after','adv_std','entropy_squashed_mc'],
            ['近似 KL','裁剪比例','Actor 梯度范数','Critic 解释方差','优势标准差','有界策略样本熵']):
            a.plot(d.to_version,d[k],color=color('F'+str(s)),lw=1.4,label=str(s));a.set_title(t)
    ax[0,0].legend(ncol=3)
    save(f,'diagnostics')
    f,ax=grid(3,2,'物理回报与品质代价','归约 · 按任务累计，24 次滑动均值。均力项已扣同人体同条件的匹配基准。')
    for s,d in tr.groupby('seed'):
        for a,ks,t in zip(ax.flat,[['JF'],['JM'],['mean','phase_means'],['track','jerk','rate'],['Q5_excess'],['smooth','failure']],
          ['累计力成本','累计矩成本','整程与分相均力成本','跟踪、jerk、力变化率','终端品质超额','振荡和失败成本']):
            v=d[['cost_'+k for k in ks]].sum(axis=1).rolling(24,min_periods=6).mean()
            a.plot(d.trial,v,color=color('F'+str(s)),lw=1.6,label=str(s))
            a.set_title(t)
    ax[0,0].legend(ncol=3)
    save(f,'costs')
    f,ax=grid(2,2,'开发队列中的确定性表现','归约 · 每点为固定三人等权平均或通过数。空心大圈标出按每个种子的全部开发结果选取的版本。')
    dev=runs[(runs.split=='dev')&(runs.control=='F')]
    for s,v in dev.groupby('seed'):
        for a,k,t in zip(ax.flat,['gain','mean_gain','return_gain','Q5'],['累计力降幅 (%)','整程均力降幅 (%)','回程均力降幅 (%)','Q5 通过数 / 3']):
            vals=v.groupby('version')[k].agg('sum' if k=='Q5' else 'mean')
            c=color('F'+str(s))
            best=int(v.loc[v.selected,'version'].iloc[0])
            a.plot(vals.index,vals.values,label=str(s),color=c,marker='.',lw=1.5)
            a.scatter(best,vals[best],s=94,facecolors='none',edgecolors=c,lw=2)
            a.axhline(0,lw=.7,color=gray)
            a.set_title(t);a.set_xlabel('种子内训练任务数')
            if k=='Q5':a.set_yticks(range(4));a.set_ylim(-.22,3.22)
    ax[0,0].legend(ncol=3);save(f,'development')
def bars(a,names,values,title,digits=2):
    a.barh(np.arange(len(names)),values,color=[color(k) for k in names],height=.67)
    a.set_yticks(np.arange(len(names)),labels=[label(k) for k in names])
    a.invert_yaxis()
    a.grid(False);a.grid(axis='x',color='#dde5ea',lw=.6)
    a.set_title(title)
    a.set_xlim(0,max(values)*1.24)
    for y,v in enumerate(values):a.text(v+max(values)*.012,y,f'{v:.{digits}f}',va='center',fontsize=9.5)
def compare():
    panel=readtable('panel')
    m=panel[panel.split==split].set_index('arm')
    names=[k for k in ARMS+['F'+str(s) for s in SEEDS]+['H'] if k in m.index and m.loc[k,'P0']==m.loc[k,'N']]
    sub=where+' · 配对归约，先在同人内合并噪声条件，再对人体等权。仅展示整组 P0 全通过的控制器。'
    for title,file,keys,units in [('物理负担与时间','burden',['jf','fmean','jm','time'],['累计力 (N·s)','整程均力 (N)','累计矩 (N·m·s)','时长 (s)']),
        ('各阶段交互力','phase',['outF','holdF','retF','fpeak'],['去程均力 (N)','驻留均力 (N)','回程均力 (N)','整程峰力 (N)'])]:
        f,ax=grid(2,2,title,sub,h=3.6)
        for a,k,t in zip(ax.flat,keys,units):bars(a,names,m.loc[names,k],t)
        save(f,file)
    f,ax=grid(1,2,'累计降力与多目标 Pareto 前沿',where+' · 左图负值代表 JF 减少。右图菱形为四目标非支配策略，圆形为其余策略，空心未通过共同 Q5。',h=5.1)
    a=ax[0,0]
    y=np.arange(len(names));u=m.loc[names]
    a.barh(y-.18,u.time_term,height=.34,color='#4368af',label='时间项')
    a.barh(y+.18,u.mean_term,height=.34,color='#c4642b',label='均力项')
    a.set_yticks(y,labels=list(map(label,names)));a.invert_yaxis();a.axvline(0,color=gray,lw=.8)
    a.set_title('整程 JF 变化 (N·s)');a.legend()
    a=ax[0,1];a.set_title('逐人平均降幅 (%)')
    for num,k in enumerate(names):
        v=m.loc[k]
        a.scatter(v.gain,v.return_gain,s=90,marker='D' if v.front else 'o',facecolor=color(k) if v.Q5==v.N else 'white',edgecolor=color(k),lw=2,label=label(k)+(' *' if v.front else ''))
    a.set_xlabel('整程 JF 降幅 (%)');a.set_ylabel('回程均力降幅 (%)')
    a.axhline(0,color=gray,lw=.7);a.axvline(0,color=gray,lw=.7)
    a.legend(loc='upper left',bbox_to_anchor=(1.0,1.0),title='* 四目标前沿',title_fontsize=9)
    save(f,'front')
    f,ax=grid(1,2,'逐条件品质资格与相对负担',where+' · 左图为通过任务数。右图按本人 B 归一后平均，正值为负担增加。色阶截断至 ±10%，通过判定使用原始数值。',h=4.7,w=14.8)
    a=ax[0,0]
    for i,k in enumerate(['P0',*Q]):
        a.barh(y+.2*(i-1.5),u[k],height=.19,label=k)
    a.set_yticks(y,labels=list(map(label,names)));a.invert_yaxis();a.legend(ncol=4,loc='lower center',bbox_to_anchor=(.5,-.19))
    a.set_xlim(0,u.N.max()+.3);a.xaxis.set_major_locator(MaxNLocator(integer=True))
    a.set_title('资格通过数')
    a=ax[0,1]
    quality=readtable('quality')
    q=quality[(quality.split==split)&quality.selected].groupby('arm').mean(numeric_only=True)
    columns=['jm','fpeak','mpeak','j_H','j_K','track_H','track_K','fr','frpeak','fmean']
    mat=q.loc[names,columns].values
    a.grid(False);a.imshow(mat,cmap='RdBu_r',vmin=-10,vmax=10,aspect='auto')
    a.set_title('相对 B 变化 (%)')
    a.set_yticks(y,labels=list(map(label,names)))
    a.set_xticks(range(len(columns)),['JM','峰力','峰矩','髋 J','膝 J','髋误差','膝误差','力率','峰力率','均力'],rotation=35,ha='right')
    for i,j in np.ndindex(mat.shape):
        a.text(j,i,f'{mat[i,j]:.1f}',ha='center',va='center',fontsize=7.6,color='white' if abs(mat[i,j])>5.8 else dark)
    save(f,'quality')
def shade(a,z):
    q=np.where(z['phase']=='HOLD')[0]
    a.axvspan(z['t'][q[0]],z['t'][q[-1]],color='#dde5ee',alpha=.45,lw=0)
    a.set_xlim(0,z['t'][-1]+.08)
def example():
    g=runs[(runs.split==split)&(runs.arm==primary)&runs.P0&runs.selected].sort_values(['h','noise'])
    match=g.iloc[0]
    n=match.run
    a,b=trace(n),trace(match.base)
    title=where+' · '+match.h+'，测量 '+str(match.noise)+'，'+label(primary)+'。实测轨迹及差分归约，阴影为 F 的 HOLD。'
    f,ax=grid(3,2,'人体轨迹与参考跟踪',title)
    for i,l in enumerate(['髋','膝']):
        s=ax[0,i]
        s.plot(a['t'],a['ref'][:,i],lw=2.5,color='#e5a25c',label='F 原生已发参考')
        s.plot(b['t'],b['q'][:,i],lw=1.6,color=dark,label='B 实际')
        s.plot(a['t'],a['q'][:,i],lw=1.4,color=color(primary),ls='--',label='F 实际')
        s.set_title(l+'角度 (°)');s.legend(ncol=3)
        for z,c,k in [(b,dark,'B'),(a,color(primary),'F')]:
            ax[1,i].plot(z['t'],z['q'][:,i]-z['ref'][:,i],color=c,label=k,lw=1.)
            ax[2,i].plot(z['t'],z['v'][:,i],color=c,label=k,lw=1.)
        ax[1,i].set_title(l+'跟踪误差 (°)');ax[2,i].set_title(l+'速度 (°/s)')
        ax[2,i].set_xlabel('任务时间 (s)')
    for s in ax.flat:shade(s,a)
    save(f,'tracking')
    f,ax=grid(3,2,'协调、动力学与交互负担',title)
    for z,c,k in [(b,dark,'B'),(a,color(primary),'F')]:
        pr=progress(z['q'])
        for s,v,t in zip(ax.flat,[pr[:,0]-pr[:,1],np.linalg.norm(z['a'],axis=1),z['f'],z['m'],z['j'][:,0],z['j'][:,1]],
                ['伸展端至屈曲端归一化髋进度减膝进度 (百分点)','双轴加速度范数 (rad/s²)','交互力 (N)','交互矩 (N·m)','髋 jerk (rad/s³)','膝 jerk (rad/s³)']):
            s.plot(z['t'],v,color=c,label=k,lw=1.1,alpha=.86);s.set_title(t)
    for s in ax.flat:shade(s,a);s.legend()
    save(f,'motion')
    u=np.load(R/n/'fast.npz');d=np.load(R/n/'action.npz')
    f,ax=grid(3,2,'同拍基准、神经修正与实际执行',title)
    for i,l in enumerate(['髋','膝']):
        ax[0,i].plot(a['t'],u['nominal_tau'][:,i],color=dark,label='同状态 B')
        ax[0,i].plot(a['t'],u['fused'][:,i],color=color(primary),label='融合后',ls='--')
        ax[0,i].set_title(l+'广义控制 (N·m)');ax[0,i].legend()
        ax[1,i].plot(a['t'],u['fused'][:,i]-u['nominal_tau'][:,i],color=color(primary),lw=1.)
        ax[1,i].set_title(l+'实际增量 (N·m)')
    ax[2,0].plot(a['t'],u['actual']-u['b6'],lw=.9)
    ax[2,0].set_title('实写与同拍名义六轴命令差 (N·m)')
    ax[2,0].legend(['J'+str(i) for i in range(1,7)],ncol=3)
    ax[2,1].plot(a['t'],u['executed']*180/np.pi,lw=1.)
    ax[2,1].set_title('准入后位置修正 (°)');ax[2,1].legend(['髋','膝'])
    for s in ax.flat:shade(s,a)
    save(f,'command')
    head=title.split('，阴影')[0]+'。'
    f,ax=grid(2,2,'动作如何通过执行链',head+' 解码按 100 Hz，平滑与实写按 200 Hz 计数。')
    for i,l in enumerate(['髋','膝']):
        s=ax[0,i]
        edges=np.histogram_bin_edges(np.degrees(np.r_[d['decoded'][:,i],u['projected'][:,i],u['executed'][:,i]]),bins=45)
        for x,k,col in [(np.degrees(d['decoded'][:,i]),'解码',dark),(np.degrees(u['projected'][:,i]),'平滑后','#c38b38'),(np.degrees(u['executed'][:,i]),'准入后',color(primary))]:
            s.hist(x,bins=edges,weights=np.ones_like(x)/len(x)*100,histtype='step',color=col,label=k,lw=1.45)
        s.set_title(l+'位置修正分布 (°，每箱占比 %)');s.legend()
    gates=collections.Counter(u['gate'])
    s=ax[1,0];s.barh(list(gates),list(gates.values()),color='#527890');s.set_title('FAST 门控次数')
    for i,v in enumerate(gates.values()):s.text(v+5,i,str(v),va='center')
    s.set_xlim(0,max(gates.values())*1.18)
    s=ax[1,1];s.hist(np.linalg.norm(u['actual']-u['b6'],axis=1),bins=45,color=color(primary))
    s.set_title('六轴实际命令差范数 (N·m，次数)')
    s.text(.98,.91,'滤波修改 '+str(np.sum(np.any(u['filter_change']!=0,axis=1)))+' 拍',ha='right',transform=s.transAxes)
    save(f,'distribution')
    f,ax=grid(2,2,'区分速度变化与髋膝路径变化',head+' 右列按相同双轴平均进度取首次穿越。')
    for row,ph in enumerate(['OUTBOUND','RETURN']):
        for arm in ['B','R17v','three09','Phase',primary,'H']:
            h=runs[(runs.split==split)&(runs.arm==arm)&runs.P0&runs.selected&(runs.h==match.h)&(runs.noise==match.noise)]
            if len(h)!=1:continue
            z=trace(h.iloc[0].run)
            mask=z['phase']==ph
            v=z['q'][mask];x=progress(v)
            if ph=='RETURN':x=100-x
            secs=z['t'][mask];secs=secs-secs[0]
            k={'color':color(arm),'label':label(arm),'lw':1.55,'ls':'--' if arm==primary else '-'}
            ax[row,0].plot(secs,x.mean(1),**k)
            ax[row,1].plot(np.arange(10,91),contour(v,ph)-contour(b['q'][b['phase']==ph],ph),**k)
        ax[row,0].set_title(cn[ph]+'双轴平均进度 (%)')
        ax[row,1].set_title(cn[ph]+'髋进度减膝进度相对 B 的变化 (百分点)')
        ax[row,0].set_xlabel('相内时间 (s)');ax[row,1].set_xlabel('双轴平均进度 (%)')
    ax[0,0].legend(ncol=2)
    save(f,'paths')
def generalization():
    g=runs[(runs.split=='test')&runs.selected&runs.P0]
    f,ax=grid(2,2,'未见仿真人体的逐条件结果','独立验证 · 每个人体两个噪声条件。点表示配对降幅，折线连接人内两条件均值。负值表示高于 B。')
    for a,k,t in zip(ax.flat,['gain','return_gain','mean_gain','moment_gain'],['累计力降幅 (%)','回程均力降幅 (%)','整程均力降幅 (%)','累计矩降幅 (%)']):
        for arm,d in g.groupby('arm'):
            if arm not in ['R17v','Phase','Mild','H'] and not arm.startswith('F'):continue
            grouped=d.groupby('h')[k].mean()
            a.plot(grouped.index,grouped,color=color(arm),label=label(arm),lw=1.25,ls='-' if arm.startswith('F') else '--')
            a.scatter(d.h,d[k],s=13,color=color(arm))
        a.axhline(0,lw=.8,color=gray);a.set_title(t)
    ax[0,0].legend(ncol=3)
    save(f,'people')
def runtime():
    z=np.load(DATA/'timing_us.npz')
    f,ax=grid(1,2,'在线推理与主机全链开销',where+' · 主机实测，单位 ms，对数横轴。分项有包含关系，不能相加。虚线为 5 ms FAST 周期。',h=4.4)
    for a,keys,text in zip(ax.flat,[['actor','blend','allocator','filter','nominal','write'],['sensor_to_apply','cycle','request_age']],
                           [['Actor','融合及复核','分配','滤波批计算','名义反馈链','原生写入事务'],['观测至实写','相邻观测间隔','高层请求至激活']]):
        for k,t in zip(keys,text):
            x=np.sort(z[primary+'_'+k])/1000
            a.plot(x,np.arange(1,len(x)+1)/len(x),label=t,lw=1.65)
        a.axvline(5,color=gray,ls='--',lw=1.1)
        a.set_xscale('log');a.set_ylim(0,1.02);a.set_xlabel('墙钟延迟 (ms)');a.set_ylabel('经验累计概率');a.legend(loc='lower right')
    save(f,'runtime')
if __name__=='__main__':
    DATA=Path(sys.argv[1]);OUT=Path(sys.argv[2]);OUT.mkdir(parents=True,exist_ok=False)
    readtable=lambda k:pd.read_csv(DATA/(k+'.csv'))
    runs=readtable('runs')
    split='test' if 'test' in runs.split.values else 'dev'
    where='独立验证' if split=='test' else '开发'
    primary='F'+str(read(P/'protocol/frozen.json')['primary']) if split=='test' else 'F'+str(SEEDS[0])
    training()
    if split=='test':compare();example();generalization();runtime()
