"""Rebuild the Markdown evidence tables from the sealed per-episode CSVs."""
from study import *
import pandas as pd
from collections import Counter
ALL=ARMS+['F'+str(s) for s in SEEDS]+['H']
LABEL={'three09':'三步 09','Phase':'BL2 Phase','State':'BL2 State'}
PHASE={'TASK':'整程','OUTBOUND':'去程','HOLD':'驻留','RETURN':'回程'}
def label(k):return LABEL.get(k,k)
def f(x,d=3):return '—' if pd.isna(x) else f'{x:.{d}f}'
def nums(v,keys,d=3):return [f(v[k],d) for k in keys.split()]
def table(out,header,rows):
    h=header.split()
    def line(row):
        assert len(h)==len(row),(h,row)
        return '| '+' | '.join(map(str,row))+' |'
    out.extend([line(h),line(['---']+['---:']*(len(h)-1)),*[line(r) for r in rows],''])
def pair(v,a,b,d=3):return f(v[a],d)+' / '+f(v[b],d)
def main(folder,dest):
    p=Path(folder)
    def csv(k):return pd.read_csv(p/(k+'.csv'))
    r=csv('runs');tr=r[r.split=='train']
    ck=csv('checkpoints');panel=csv('panel')
    dev=r[(r.split=='dev')&(r.control=='F')]
    stage=csv('stages');matches=csv('matching');control=csv('controls');reach=csv('reach')
    mix=csv('mix');paired=csv('comparisons');clock=csv('runtime')
    out=['# BL2-N 逐项复核表','',
         '本附表由 [tables_n.py](tables_n.py) 从 [归约数据](analysis/) 生成。所有量来自本机仿真、实测计时或明示的统计归约。策略代号 F 后附训练种子。髋、膝以斜杠分列。小数仅在展示时舍入。正降幅指相对同人同测量 B 的负担下降，时间差及分解项取本臂减 B。','',
         '## 1　训练与选模','',
         '训练为带探索的任务，每行 64 次。回报为逐任务和的均值。通过数以 64 为分母，降幅为 %。准入率为逐任务 FAST 比例的均值。','']
    rows=[]
    for (s,b),v in tr.groupby(['seed',(tr.trial-1)//64]):
        a=v.mean(numeric_only=True)
        rows.append([f'{s} · {64*b+1}–{64*b+64}',int(v.samples.sum()),v.P0.sum(),v.Q5.sum(),f(a.reward,5),
                     *nums(a,'gain mean_gain return_gain',4),f(100*a.accepted,2),pair(a,'dH','dK',4)])
    table(out,'种子及任务 决策 P0 Q5 回报 JF降幅 均力降幅 回程均力降幅 准入% 修正RMS°',rows)
    out+=['### 每次更新的诊断分布','',
          '均值及分位点以完整更新批次为单位。Actor、Critic 损失和梯度为各更新内小批均值，梯度在裁剪前计算。解释方差针对 GAE 目标。熵为有界连续分布样本估计，单位 nat。σ 在 tanh 前度量。','']
    rows=[]
    diagnostics=dict(policy_loss='策略损失',value_loss='价值损失',actor_grad='Actor 梯度',critic_grad='Critic 梯度',
         final_kl='更新后近似 KL',final_clip='更新后裁剪比例',entropy_squashed_mc='有界熵',ev_after='解释方差',
         q05='优势 P05',q50='优势 P50',q95='优势 P95',adv_std='优势标准差',sigmaH='髋 σ',sigmaK='膝 σ',
         actor_change='Actor 变化范数',critic_change='Critic 变化范数',ratio_log_error='旧 logp 最大复算误差')
    for s,d in ck.groupby('seed'):
        for k,name in diagnostics.items():
            vals=d[k]
            rows.append([s,name,*[format(float(x),'.6g') for x in (vals.min(),vals.median(),vals.mean(),vals.max(),vals.iloc[-1])]])
    table(out,'种子 指标 最小 中位 平均 最大 末次',rows)
    out+=['### 训练各成本','',
          '各数为先逐任务求和再平均的训练成本，回报等于合计的相反数。均力及分相项允许负值。','']
    rows=[]
    for k,word in zip('JF JM time mean phase_means track jerk rate smooth Q5_excess failure'.split(),
            '累计力 累计矩 时间 均力 分相均力 跟踪 jerk 力变化率 修正变化 终端超额 失败'.split()):
        rows.append([word,*[f(v['cost_'+k].mean(),7) for _,v in tr.groupby('seed')]])
    table(out,'分项 '+' '.join(str(s) for s in sorted(tr.seed.unique())),rows)
    out+=['### 全部确定性开发点','',
          '★ 为每个种子按 P0、Q5、加权降幅和较早版本依次选出的模型。各门分母为 3。分值及三项降幅以 % 计，驻留列为三人平均实际 HOLD 秒数。','']
    rows=[]
    for (s,k),d in dev.groupby(['seed','version']):
        a=d.mean(numeric_only=True);g=read(P/'logs'/f'dev_{s}_{k}.json')
        assert d.P0.sum()==g['key'][0] and d.Q5.sum()==g['key'][1]
        if d.P0.all():assert np.allclose([a.gain,a.mean_gain,a.return_gain],g['gains'],atol=1.e-9,rtol=0)
        dwell=stage[(stage.phase=='HOLD')&stage.run.isin(d.run)].time.mean()
        rows.append([str(s),str(k)+(' ★' if d.selected.all() else ''),d.P0.sum(),d.Q0.sum(),d.Q5.sum(),d.Q10.sum(),
            *nums(a,'gain mean_gain return_gain',4),f(g['key'][2],4),f(dwell),pair(a,'dH','dK',4)])
    table(out,'种子 版本 P0 Q0 Q5 Q10 JF降幅 均力降幅 回程降幅 分值 驻留 修正RMS°',rows)
    out+=['## 2　配对表现和各相归约','',
          '每名仿真人体内先合并测量条件，再对人体等权。物理列取完整配对。只有 P0 全通过的臂可参与总体排序。累计力 JF 单位 N·s，累计矩 JM 单位 N·m·s，均力、峰力为 N，峰矩为 N·m，时间为 s。','']
    for split,word in [('dev','开发'),('test','独立验证')]:
        tab=panel[panel.split==split].set_index('arm')
        if tab.empty:continue
        names=[k for k in ALL if k in tab.index]
        g=r[(r.split==split)&r.selected]
        m=matches[(matches.split==split)&matches.selected]
        out+=[f'### {word}队列','',
              f'有完整比较的 {len(m)} 条记录中，配置相同 {m.same_case.sum()} 条，任务前状态及命令指纹与同条件 B 相同 {m.equal_prefix.sum()} 条。包含 B 自比。指纹覆盖 commissioning 和恢复全段的采样时刻、阶段、人体估计及评估真值、机器人运动、cuff 力和矩、记录的模型参数及实写命令。任务首拍只比干预前状态和测量。','']
        rows=[]
        for arm in names:
            a=tab.loc[arm]
            rows.append([label(arm),int(a.N),int(a.P0),int(a.Q0),int(a.Q5),int(a.Q10),*nums(a,'jf fmean jm time fpeak mpeak')])
        table(out,'策略 总数 P0 Q0 Q5 Q10 JF 均力 JM 时间 峰力 峰矩',rows)
        out+=['前四项目标为高 JF 降幅、高均力降幅、高回程均力降幅和低品质超额。第五项加入 JM 降幅。超额为每例在各品质项上超过 Q5 相对限额的最大正百分点，再按人平均。通过资格一律用未舍入原评分器。','']
        rows=[]
        for arm in names:
            a=tab.loc[arm]
            flag=lambda x:'—' if pd.isna(x) else '是' if x else '否'
            rows.append([label(arm),*nums(a,'gain mean_gain return_gain moment_gain worst_Q5',4),flag(a.front),flag(a.front_JM)])
        table(out,'策略 JF降幅% 均力降幅% 回程降幅% JM降幅% 超额 四项前沿 五项前沿',rows)
        out+=['**时长与均力**　时间项及均力项之和为实际 JF 变化，单位 N·s。相内贡献和占比贡献之和为整程均力降幅，单位为百分点。','']
        rows=[]
        for arm in names:
            a=tab.loc[arm]
            ds=mix[(mix.split==split)&(mix.arm==arm)&mix.selected]
            z=ds.groupby(['h','noise'])[['within_pp','share_pp']].sum().groupby('h').mean().mean()
            rows.append([label(arm),*nums(a,'time_term mean_term',4),*nums(z,'within_pp share_pp',4)])
        table(out,'策略 时间项 均力项 相内贡献 占比贡献',rows)
        out+=['**各相负担**　时间项及均力项均为 N·s，按每相自己的实际时长计算。最后一列为该阶段均力降幅。','']
        rows=[]
        for arm in names:
            for ph in PH:
                a=stage[(stage.split==split)&stage.selected&(stage.phase==ph)&(stage.arm==arm)]
                z=a.groupby('h').mean(numeric_only=True).mean()
                rows.append([label(arm),PHASE[ph],*nums(z,'time jf fmean jm time_term mean_term mean_gain',4)])
        table(out,'策略 阶段 时间 JF 均力 JM 时间项 均力项 降幅%',rows)
        out+=['**品质和运动**　误差为度，jerk 为 rad/s³，力变化率为 N/s。先给出 RMS 再给出峰值。','']
        rows=[]
        for arm in names:
            a=tab.loc[arm]
            rows.append([label(arm),*[pair(a,i+'_H',i+'_K') for i in ('track','trackpeak','j','jp')],*nums(a,'fr frpeak')])
        table(out,'策略 跟踪RMS 跟踪峰值 jerk的RMS jerk峰值 力变化率RMS 力变化率峰值',rows)
        rows=[]
        for arm in names:
            d=g[g.arm==arm]
            tally=Counter(k for value in d.violations5.dropna() for k in value.split('|') if k)
            rows.append([label(arm),len(d)-d.Q5.sum(),'、'.join(f'{k} × {n}' for k,n in tally.most_common()) or '无'])
        table(out,'策略 Q5未过数 各项超限次数（可重叠）',rows)
        out+=['**神经策略与对照直接配对**　正值表示第一列的相应负担更低。胜数以未舍入值严格大于零计算。双方 Q5 为同一条件两者均过门的例数。','']
        rows=[]
        for (arm,c),v in paired[paired.split==split].groupby(['arm','control']):
            a=v.groupby('h').mean(numeric_only=True).mean()
            rows.append([arm,label(c),len(v),v.bothQ5.sum(),(v.jf>0).sum(),(v.retF>0).sum(),*nums(a,'jf fmean retF jm',4)])
        table(out,'种子策略 对照 配对数 双方Q5 JF胜 回程胜 JF降幅% 均力降幅% 回程降幅% JM降幅%',rows)
    out+=['## 3　实际运动和控制权限','',
          '配对运动比较以度和 °/s 计。路径差为 10% 至 90% 共同平均进度上髋减膝进度差相对 B 的 RMS，单位百分点。参考、角度和速度按相内等比例时刻对齐。驻留相不定义路径差。','']
    for split,word in [('dev','开发'),('test','独立验证')]:
        v=reach[(reach.split==split)&reach.selected]
        if v.empty:continue
        out+=[f'### {word}实际改变','']
        rows=[]
        for (arm,ph),sub in v[v.phase!='TASK'].groupby(['arm','phase']):
            x=sub.groupby('h').mean(numeric_only=True).mean()
            rows.append([label(arm),PHASE[ph],f(x.path_rms,4),*[pair(x,i+'_H',i+'_K',4) for i in ('ref','q','track','speed')]])
        table(out,'策略 阶段 路径差 参考差 实际角差 误差之差 速度差',rows)
        out+=['速度列按相内 40%–80% 与末 20% 分别取平均绝对速度。末速度和末位置为最后一个实际执行区间左端的带符号读数。加速度为 rad/s²，角度为度。','']
        rows=[]
        subset=control[(control.split==split)&control.selected]
        for (arm,ph),sub in subset[subset.phase!='TASK'].groupby(['arm','phase']):
            x=sub.groupby('h').mean(numeric_only=True).mean()
            rows.append([label(arm),PHASE[ph],*[pair(x,'H_'+i,'K_'+i) for i in ('speed_mid','speed_end','rms_acc','lastspeed','end')]])
        table(out,'策略 阶段 中后段速度 末段速度 加速度RMS 末速度 末位置',rows)
        out+=['**F 的执行链**　准入、六轴实写改变、方向相反、广义增量 RMS 相对名义 RMS 都以 % 计。方向按非零拍的广义增量与名义量点积为负计算。绝对广义增量与同状态六轴命令差为分量 RMS，单位 N·m。','']
        rows=[]
        for (arm,ph),sub in subset[subset.control=='F'].groupby(['arm','phase']):
            x=sub.groupby('h').mean(numeric_only=True).mean()
            rows.append([arm,PHASE[ph],*nums(x*100,'accepted changed opposing relative_rms'),pair(x,'dqH','dqK',4),*nums(x,'delta_rms command_rms',5)])
        table(out,'策略 阶段 准入 改变 反向 增量比 实际修正° 广义增量 六轴差',rows)
    test=r[r.split=='test'].sort_values(['arm','h','noise'])
    if len(test):
        out+=['## 4　独立验证逐条件结果','',
              '下表列出每条验证记录。P0 失败不补全程结果。完整物理量、时长、终止与逐项超额见 [逐任务表](analysis/runs.csv) 和 [品质表](analysis/quality.csv)。','']
        rows=[]
        for a in test.itertuples():
            rows.append([label(a.arm),a.h,a.noise,int(a.P0),int(a.Q5),f(a.jf),f(a.fmean),f(a.retF),
                         f(a.gain,4),f(a.mean_gain,4),f(a.return_gain,4)])
        table(out,'策略 人体 测量 P0 Q5 JF 均力 回程均力 JF降幅% 均力降幅% 回程降幅%',rows)
        out+=['### 冻结输出敏感性','',
              '量为 tanh 后单位动作的双轴 RMS 差。各相按两次测量共同的决策前缀配对。实测输出列比较两次原观测。其余每次只替换一组输入，不能解释为独立训练贡献。','']
        sen=csv('sensitivity').merge(test[['run','arm','h']],on='run',validate='many_to_one')
        rows=[]
        for (arm,ph),sub in sen.groupby(['arm','phase']):
            x=sub.mean(numeric_only=True)
            rows.append([arm,PHASE[ph],int(sub.pairs.sum()),*nums(x,'observed estimated cuff nominal',7)])
        table(out,'策略 阶段 配对决策 实测输出 估计与误差 cuff 基础广义命令',rows)
    out+=['## 5　墙钟分布','',
          '单位 ms。每个分布汇集对应全部成功任务的有效样本，计时范围彼此重叠。超 5 ms 列仅列机械计数，规划链与 Actor 的调度周期不同。详见 [微秒分布](analysis/timing_us.npz)。','']
    rows=[]
    for x in clock.sort_values(['arm','component']).itertuples():
        rows.append([label(x.arm),x.component,x.n,*[f(v/1000,4) for v in (x.mean,x.median,x.p95,x.p99,x.maximum)],f(x.over5ms*100,2)])
    table(out,'策略 分项 样本数 均值 中位 P95 P99 最大 超5ms%',rows)
    with Path(dest).open('x',encoding='utf-8') as fp:fp.write('\n'.join(out)+'\n')
    print(dest,len(out))
if __name__=='__main__':main(*sys.argv[1:])
