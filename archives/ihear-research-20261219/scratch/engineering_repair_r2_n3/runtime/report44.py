from pathlib import Path
import os,json,statistics as st,shutil,hashlib,itertools
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties

root=Path(__file__).resolve().parent
d=Path(os.environ['P43_DATA'])
def read(p):return json.loads(p.read_text(encoding='utf8'))
def n(x,digits=2):
    if x is None:return '—'
    return f'{x:.{digits}f}'
def series(xs,i=None):
    if xs is None:return '—'
    return ' / '.join(n(v) for v in (xs if i is None else [xs[j] for j in i]))
def percent(x):return n(100*x,1)+'%' if x is not None else '—'
lines=[]
def par(s):lines.extend([s,''])
def table(header,rows):
    lines.append('| '+' | '.join(header)+' |')
    lines.append('| '+' | '.join(['---']*len(header))+' |')
    for row in rows:lines.append('| '+' | '.join(str(x) for x in row)+' |')
    lines.append('')
aud={p.parent.name:read(p) for p in sorted(d.glob('measurements/*/audit43.json'))}
events={t:(read(d/'measurements'/t/'provider.json') if (d/'measurements'/t/'provider.json').exists() else []) for t in aud}
def fast_ok(x):
    f=x['fast'];p=f['p'];q=x['quant']
    return bool(p and p[0]<=5.5 and p[1]<=7.5 and p[2]<=10 and f['over10']<=.05 and x['missed']<=.15 and f['roll'] is not None and f['roll']<=6 and x['backlog']<=100 and q and q[-1]<=.25001 and x['expired_at_install']==0)
nom=[t for t in aud if t=='host_nominal01' or t=='host_fast01' or (t.startswith('host_repair') and 'late' not in t)]
best=max(nom,key=lambda t:aud[t]['longest'])
complete=[t for t in nom if aud[t]['status']=='COMPLETE']
qualified=[t for t in complete if fast_ok(aud[t]) and aud[t]['scorer']]
b=aud[best]
phy=read(d/'physical44_final.json')
windows='D:/CodexResearchEvidence/single_layer_force_mpc_v01_pilot4_4'
figdir=d/'figures';figdir.mkdir(exist_ok=True)
fig,axes=plt.subplots(2,1,figsize=(9,4.9),layout='constrained',gridspec_kw={'height_ratios':[1.6,1]})
sample=list(dict.fromkeys(['host_nominal01','host_repair02','host_repair05','host_repair08','host_repair10','host_repair11',best]))
colors={'MPC':'#1e655c','TERMINAL_CAPTURE':'#c07920','WAYPOINT_RECOVERY':'#93549a','TERMINAL':'#c07920'}
for i,t in enumerate(sample):
    x=aud[t]
    for kind,color in colors.items():
        vals=[r['effect']-x['start'] for r in x['actual_first_writes'] if r['mode']==kind]
        if vals:axes[0].scatter(vals,[i]*len(vals),marker='|',color=color,s=95)
axes[0].set_yticks(range(len(sample)),sample);axes[0].set_xlabel('TASK physical time (s)')
from matplotlib.lines import Line2D
axes[0].legend(handles=[Line2D([],[],marker='|',ls='',color=col,label=name) for name,col in [('MPC',colors['MPC']),('Terminal',colors['TERMINAL'])]],loc='lower right')
for t in ('B_nominal',best,'host_repair09'):
    p=aud[t]['fast']['p']
    if p:axes[1].plot([0,1,2],p[:3],marker='o',label=t)
axes[1].plot([0,1,2],[5.5,7.5,10],'--',color='black',label='FAST limits')
axes[1].set_xticks([0,1,2],['p50','p95','p99']);axes[1].set_ylabel('Write interval (ms)')
axes[1].legend(ncol=2,fontsize=8)
for ax in axes:ax.grid(alpha=.18)
fig.savefig(figdir/'host44.png',dpi=150)
par('# iHEAR Lab · Pilot 4.4　有限预算 MPC 与连续执行验收')
par(f'**20 Hz 真实 host 完整任务通过数为 {len(qualified)}/{len(nom)}，其中 {len(complete)} 次达到 COMPLETE。** 同机 B 名义任务完成。普通 MPC 最长连续接管出现在 {best}，共 {b["longest"]} 段，首末实际生效间隔 {n(b["unbroken_s"],3)} s。该次单独的最长窗口不能代表全任务可靠性。所有“实际”写入和正步均指 Ubuntu-Research-Verify 中由单调主机时钟驱动的 MuJoCo 原生执行。')
for t in complete:
    x=aud[t];o=x['ordinary'];f=x['fast']
    par(f'**完整 host {t}**　TASK {n(x["dur"],3)} s，原评分器{"通过" if x["scorer"] else "未通过"}。普通运动窗口 {n(o["span"],3)} s 内请求 {o["requests"]} 次，按时交付并真正接管 {o["used"]} 次，有效 {n(o["rates"][-1])} Hz，最长连续漏约 {o["longest_missing"]} 次。FAST p50/p95/p99 为 {series(f["p"],[0,1,2])} ms，最差滚动均值 {n(f["roll"])} ms。')
par('![普通段与终点段的首次实际写入，以及整段 TASK 的 FAST 分位数](figures/host44.png)')
par(f'图中每条竖线代表一个首次取得正步的参考段。独立图位于 `{windows}/figures/host44.png`。')
par('## 1　工程边界、输入身份与周期')
par('实验保留 B 的原 TASK 循环、唯一 plant owner 和 torque writer、Observer、加载反馈、Allocator、Safety Filter 与任务监督。worker 只接收观测和参考快照。默认 commissioning_only，TASK Identifier OFF。B 是唯一正式基线，Pilot 4–4.3 提供实现回归，C2 是无力项消融，D/D-U 是历史设计来源。')
par('启动实测 C、D 分别可用 60.91 和 142.54 GiB。大日志直接落在 D 盘，各 tag 独占目录，运行脚本记录前后容量。核对 298 个 WSL 文件、17 个冻结控制文件及 D1_repeat、MPC_09、MPC_10 各 16 项哈希，并按注册回执索引复查 32、12、10 个有正步的新段。MPC_09 的 Provider 早于 4.3 最终版，D1_repeat 和 MPC_10 对应的三个绑定文件与最终版一致。源码修改限于独立 4.4 scratch。开始时一次只读 git status 因目录访问失败退出，无 Git 写入。')
table(['配置','20 Hz','25 Hz 对照'],[
 ['优化 H / 目标更新 C','50 / 50 ms','40 / 40 ms'],
 ['M2 零阶保持 / 积分','10 × 5 ms，每格五节点 Gauss，除以 H 得平均预测力','8 × 5 ms，同一积分定义'],
 ['原生 0.25 ms 格','200 步，含两端 201 个 jet','160 步，含两端 161 个 jet'],
 ['停车分叉','0、5、…、50 ms，共 11 个','0、5、…、40 ms，共 9 个'],
 ['Mechanics','正常参考和每条完整停车路径各取 21 点','同一筛查口径'],
 ['目标与可行域','z=jH/A，按轴符号求速度驻点、两端加速度及 ROM；推进除以 H、任务行程和 0.26828','同一物理限制与归一化']])
par('目标为预测平均力/200 + 0.01·归一化加速度平方均值 + 0.02·归一化 jerk 平方均值 − 0.15·归一化推进率。原阶段资源与协调监督可改变候选优先级。每轴以实际未来 owner jet 接续常 jerk，C² 容差 1e−10。末入口沿原 35 ms 释放加速度再确定性停车，已验证位置/速度/加速度、ROM、几何和采样 Mechanics 的参考仍需当拍反馈授权。原终点盒、驻留和 RETURN 投影保留。')
if (d/'contracts44.json').exists():
 c=read(d/'contracts44.json');par(f'四个 50 ms 快照逐格和标量预测器回归，最大 M2 平均力差 {max(v["M2_mean_force_error_N"] for v in c):.3g} N，残差重构差 {max(v["residual_error"] for v in c):.3g}，完整格 jet 差 {max(v["grid_error"] for v in c):.3g}，11 个停车入口最大 C² 差 {max(v["C2_max"] for v in c):.3g}。')
par('## 2　截止、Anytime 搜索与代价')
par('4.3 MPC_10 的 IPC 和 owner 轮询最大值分别为 3.76、5.06 ms。当时第 16 号请求计算 33.59 ms，IPC 就绪余 9.59 ms，owner 收取余 4.61 ms，未达到 5 ms 提交余量。本轮将 worker 完成截止固定为真实分叉时钟减 16 ms，包含约 4 ms 回传、6 ms 收取与 6 ms 准入提交。worker 的实际可用预算再减派发、排队和进入 worker 前已用的时间。16 ms 属工程预算，实测仍会越界。')
par('先求合法 jerk 区间，以原 M2 对原网格排序，按原协调、进度监督优先级完整认证候选。首个通过者成为 incumbent。有剩余预算才运行至多 8 次 L-BFGS-B 迭代，只采纳收敛且通过全部认证的改进。相同候选证据在一次请求内复用。改进超出软截止时保留已有解，最终序列化和硬截止检查仍可导致未交付。从旧版到后期把精化所需余量从 20 提高至 40 ms，打包预留从 7 提高至 14 ms。充分计算版至多 18 次迭代。')
par('配对回放按原时序推进完整策略。在每个真实快照上从相同的监督状态分别执行两种搜索，交替运行先后。下面 35 ms 从完成输入编码后计时，包含解包、认证、参考格映射与输出编码，属于同进程 worker 入口回放；IPC 与 owner 数据另取自 host 试验。目标差和动作差仅对两者均交付普通 MPC 的样本计算。')
pairs=[]
for name in ('pair40','pair50','pair40_final','pair50_final'):
 if not (d/(name+'.json')).exists():continue
 x=read(d/(name+'.json'));rs=x['rows'];matched=[(r['full'],r['limited']) for r in rs if r['full'].get('mode')=='MPC' and r['limited'].get('mode')=='MPC']
 def delta(k):return [l[k]-f[k] for f,l in matched]
 def med(k,mode):return n(st.median(r[mode][k] for r in rs if r[mode].get(k) is not None))
 dist=[float(np.linalg.norm(np.asarray(l['selected'])-f['selected'])) for f,l in matched]
 pairs.append([name,len(rs),sum(r['full']['deliver35'] for r in rs),sum(r['limited']['deliver35'] for r in rs),med('first_cert_ms','full')+' / '+med('first_cert_ms','limited'),len(matched),sum(f['digest']!=l['digest'] for f,l in matched),n(np.mean(delta('cost')),6),n(np.mean(delta('pred')),4),n(np.mean(delta('progress')),5),n(np.mean(dist),4)])
table(['回放','快照','充分按时','有限按时','首证 p50 ms 充分/有限','普通配对','动作异','均 Δ目标','均 Δ预测力 N','均 Δ推进率','均 ‖Δj‖ rad/s³'],pairs)
par('Δ 为有限减充分。目标与力预测允许有符号变化。原始逐请求记录另含两个动作、jerk 代价、rank、截止处置与拒绝原因。40 ms 的测试限于冻结快照；本轮没有以它申报 25 Hz host 资格。')
par('## 3　交付与当前状态准入')
par('worker 交付带原始 capture、模型身份、固定分叉 jet、正常参考和末入口停车图的包。结果回调在每请求独立 mailbox 中解包；丢弃请求同时断开该 mailbox 的执行路径。owner 在 B 的实际服务点检查来源、年龄、目标、C²、偏差、运动储备和剩余有效期后独占提交。静态 RETURN 终点网格可在去程终点参考获准后预生成；只在模型与起终点匹配时复用，实际 offset 与当前候选仍需认证。')
par('近边界修正采用向外舍入的区间几何和精确 Bernstein 子盒。worker 预制正常及停车路径的八分子盒，owner 只检查仍可到达的后缀，停车终态保留末子盒。只接受充分证明的域，不能证明的快速检查在 owner 路径拒绝。整数公分母保存精确系数；较宽的可选偏差域只尝试廉价充分证明，再缩小到已注册半径。末版先细分难证盒，必要时使用原 50 位区间核。没有改动力矩或几何阈值。')
g=read(d/'guard_subboxes_final.json')['results'];par(f'在 D1_repeat、MPC_09、MPC_10 及 host_fast01 重建 {sum(v["boxes"] for v in g)} 个实际路径子盒。坐标外包与冻结有理实现差异 {sum(v["coordinate_mismatch"] for v in g)}，两种完整几何判定差异 {sum(v["different"] for v in g)}，owner 快速误准 {sum(v["quick_unsound"] for v in g)}。另测原始带内边界与向外一 ULP、真实子盒的 ROM 越界。该组是离线保护回归。')
timed=list(dict.fromkeys(['host_nominal01','host_fast01','host_repair01',best,*complete,'host_repair13','host_repair14']))
table(['host 试验','capture→派发 p50','可用预算 p50/p95','worker p50/p95/p99/max','完成→IPC p95','IPC→收取 p95','提交余量 p50','当前核验 p95/max'],[
 [t,n(aud[t]['campaign']['capture_to_dispatch'][0]),series(aud[t]['campaign']['budget'],[0,1]),series(aud[t]['cost']['worker']),n((aud[t]['cost']['return_ipc'] or [0,None])[1]),n((aud[t]['cost']['poll'] or [0,None])[1]),n((aud[t]['campaign']['commit_slack'] or [None])[0]),series(aud[t]['cost']['current'],[1,3])] for t in timed if aud[t].get('campaign')])
par('表中单位均为 ms。完整链的单调时钟可由 provider.json 的 capture_ns、sent、worker_start/end、ipc_ready、staged_ns、collected 和原生回执的 apply_ns、effective_activation_ns、owner_commit_host_ns 对齐。未收取的结果保留在源日志；任务终止后的回调可拉长 IPC 最大值。')
par('## 4　全部试验与原生执行')
par('Scientific 使用原 Pilot 串行物理验证入口；host 试验使用 B 原生 TASK 入口。一项启动错误源于 shell 文件换行，另一项源于 C 动态库与 Python 包装器同名，均发生在 TASK 之前。保留 sci_full.log 和 sci_limit02.log。host_nominal01 完成原生结果落盘后，归档脚本末行因运行中编辑而报错；分析使用已闭合的原生回执。')
scirows=[]
for p in sorted((d/'runs').glob('sci_*/D_RESULT.json')):
    r=read(p);sp=p.parent/'scoring/score.json';score=read(sp) if sp.exists() else {}
    scirows.append([p.parent.name,r['status'],r['phase'],n(r['task_elapsed_s'],3),r['decisions'],'通过' if score.get('pass') else '未通过',r['reason'] or '完成'])
table(['Scientific','结局','阶段','物理 s','决策','原评分','原因'],scirows)
par('sci_reference 是 4.3 搜索顺序的 50 ms 新参考，含 3 次求解器报告未收敛。sci_reference_final 只允许已收敛的优化结果或已认证网格动作。早期 Scientific 限预算器只在计算中检查截止，有一次末尾 Mechanics 返回后超过预算；最终版本在整包决策返回前也检查时钟。host 各版另有编码完成后的最终硬截止。')
def cause(t,x):
    es=events[t]
    if t.startswith('B_'):return '完成' if x['status']=='COMPLETE' else x.get('failure_reason') or x['status']
    if x['loaded_stops']:return '加载低速保持完成，任务截尾'
    if x.get('last_attempt_error'):
        msg=x['last_attempt_error']
    else:msg=x.get('exception') or x.get('failure_reason') or (es[-1].get('reason') if es else '') or x['status']
    for token,label in [('COVERAGE_EXHAUSTED','owner 单笔覆盖耗尽'),('stale first','新段首写源龄到限'),('missed legal prefix','共同前缀或来源期限到限'),('offset','实际偏差未获证'),('STARTUP_RESULT','启动无及时结果')]:
        if token in str(msg):return label
    return str(msg).replace('|','/')
table(['host 试验','TASK s','请求','普通有正步','终点/恢复有正步','最长连续段 / s','有限续行 次 / 实际 ms','结果'],[
 [t,n(x['dur'],3),x['requests'],x['primary_count'],x['normal']-x['primary_count'],f'{x["longest"]} / {n(x["unbroken_s"],3)}',f'{x["releases"]} / {n(x["steps"].get("CONTINUE35",0)*.25,2)}',cause(t,x)] for t,x in aud.items()])
par('早期 host_fast01 将宽盒证明交给原核回退，仍耗尽单笔覆盖。repair01–02 将当拍查询改为 worker 提供的精确子盒与 owner 充分判定。repair02 到达 HOLD 后，RETURN 第一笔错误地沿用了首次启动截止；后续版本沿已认证的静止终态及原来源接续。repair03–04 使用 70 ms 提前量，repair05–07 使用 75 ms 并加入整数子盒。repair08–09 将 worker 残差按原公式从同一已捕获观测计算，owner 固定逻辑 CPU 2，worker 固定 4，结果管理线程用 6，主进程 Python 切换间隔 1 ms。同条件的 B_pinned44 只改变调度配置。固定 CPU 的 B_pinned44 触发 TASK_VELOCITY_LIMIT。因该调度组合连 B 也未完成，repair10–11 恢复 B_nominal 的历史亲和集合 2、6、8、10；worker 保持 CPU 4。')
par('## 5　普通运动频率、FAST 与年龄')
par('普通窗口从每组首个普通请求的固定分叉至该组末分叉再加一周期，包含末端失约和 35 ms 重试；恢复、终点捕获与 HOLD 分组剔除。每一列 Hz 都用对应实际事件计数除以同一窗口的暴露时间。完成要求 worker 有可用包，按时交付要求已解包且在分叉前留足 5 ms。接管要求新段首笔 TRACK 已写且出现正步。更新间隔取同组首写的实际原生生效时钟。末端未决请求按失约计；截尾窗只代表已观察部分。')
table(['试验','窗口 s','派发 / 完成 / 按时 / 接管 Hz','首写间隔 p50/p95/max ms','漏约','连续漏约上限 次','续行占普通及续行正步','窗口归属 FAST 写 Hz'],[
 [t,n(x['ordinary']['span'],3),series(x['ordinary']['rates']),series(x['ordinary']['gap_ms'],[0,1,3]),percent(x['ordinary']['missing']),x['ordinary']['longest_missing'],percent(x['ordinary']['continuation_ms']/x['ordinary']['physical_ms'] if x['ordinary']['physical_ms'] else None),n(x['ordinary']['write_hz'])] for t,x in aud.items() if x.get('ordinary')])
par('FAST 以下用整个已执行 TASK 的实际 apply 时钟，包括启动、终点和制动。p50/p95/p99 门限分别为 5.5/7.5/10 ms，>10 ms ≤5%，漏格 ≤15%，滚动 1 s 均值 ≤6 ms，积压 ≤100 ms，量化 ≤0.25 ms，过期反馈实写为零。窗口不足一秒的滚动指标记缺测。')
table(['试验','FAST Hz','间隔 p50/p95/p99 ms','>10 ms / 漏格','最差滚动 ms','积压 / 量化上界 ms','host 安装延迟 p95/max ms','过期实写','全项'],[
 [t,n(x['fast']['hz']),series(x['fast']['p'],[0,1,2]),percent(x['fast']['over10'])+' / '+percent(x['missed']),n(x['fast']['roll']),n(x['backlog'])+' / '+n(x['quant'][-1] if x['quant'] else None,4),series(x['cost']['install_lag'],[1,3]),x['expired_at_install'],'通过' if fast_ok(x) else '未取得'] for t,x in aud.items()])
par('量化量取 writer 完成至向上取整的原生格。软件安装延迟单取 owner_commit_host_ns 减 effective_activation_ns。年龄表分四个时点，均以 ms 计。Phase B 合同对激活年龄要求 <100 ms；strict55 是历史比较。反馈列保守取实际安装与格点的较晚者。')
table(['试验','原评分激活最大 / 回执注册最大','首笔新段实用最大','普通后续规划源最大','反馈最大','激活 / 首用超 strict55 笔'],[
 [t,n(x.get('age'))+' / '+n(x['registration_age'][-1] if x['registration_age'] else None),n(x['host_suffix_age'][-1] if x['host_suffix_age'] else None),n(x['follow_reference_age_ms'][-1] if x['follow_reference_age_ms'] else None),n(x['feedback_age'][-1] if x['feedback_age'] else None),f'{x["strict55_activation_exceed"]} / {x["strict55_first_exceed"]}'] for t,x in aud.items()])
par('原评分缺值表示任务异常结束或缺少可评分的完整生命周期；已提交包的回执年龄仍可逐笔重建。后续执行沿用原 capture。')
par('## 6　失约、有限续行和加载停车')
par('预提交当前正常段与末入口停车。更新失约时先完成已授权参考，在首段满足原条件时只允许一次 35 ms 释放段重试；重试从该未来 jet 重新认证。再失约即锁存停车。每次实写受当拍估计、偏差外推、模型、有效参考和 30 ms 单笔期限约束。只有实际 TRACK 扭矩、正步、闭合回执和连续 0.5 s 加载低速保持齐备时才记录 loaded_stop。')
for t in ['host_nominal01','host_model01','host_model02','host_stale01','host_delay01','host_delay02','host_repair_late','host_repair_late02','host_repair_late03','d1_late']:
    x=aud[t];es=events[t];rq=[e for e in es if e['event']=='request']
    invalid=[e['id'] for e in rq if e.get('invalid_result')]
    injected=[e['id'] for e in rq if e.get('inject')]
    latched=x.get('latch_ns')
    late=[e['id'] for e in rq if latched and e.get('staged_ns',0)>latched and e.get('packet_bytes',0)>0]
    loaded=x['loaded_stops']
    resumed=[e['id'] for e in rq if e.get('retry') and any(f['id']==e['id'] for f in x['actual_first_writes'])]
    par(f'**{t}**　拒绝身份/年龄请求 {invalid}，人工计算延迟 {injected}，实际续行 {n(.25*x["steps"].get("CONTINUE35",0))} ms，重试后有正步的新段 {resumed}。'+(f'低速保持 {n(loaded[-1]["time"]-loaded[-1]["hold_since"],3)} s，最后闭合回执 {loaded[-1]["last_closed"]} 为 {loaded[-1]["steps"]} 步。' if loaded else '本次未观察到完整加载停车。')+(f'锁存后收到的完整非空包 {late}，锁存后新普通接管 {x.get("armed_after_latch",[])}。' if latched else '未到达制动锁存。'))
par('方括号列出实际 request ID；空表表示本次未观察到对应事件。')
par('当前真实偏差保护和补充子盒回归覆盖实际路径的边界，主动 ROM/一 ULP 越界是离线注入。异常终止按安全资格失败处理。所有可审计 TASK 回执中，未授权正步、实写扭矩与正步扭矩不符、超认证步数分别为 '+ ' / '.join(str(sum(x.get(k,0) for x in aud.values())) for k in ['unowned','actual_torque_mismatch','native_excess'])+'。')
par('## 7　物理性能、人体矩阵与 Identifier')
par('下表只列完整任务。B_science 来自冻结 4.2 同环境 Scientific 对照；B_nominal 是本轮完整 host 对照。均力为稠密力范数对时间的积分除以时长，力变化率为相邻原生格力范数差分最大值。速度、加速度和 jerk 使用历史速度差分口径，列髋/膝。')
table(['完整任务','时间 s','均力 N / 累计 N·s','峰力 N / 峰矩 N·m','力率 N/s','峰速 °/s','峰加速度 °/s²','峰 jerk °/s³','跟踪 RMS °','峰扭矩占限','原评分'],[
 [t,n(v['duration'],3),n(v['mean'])+' / '+n(v['impulse']),n(v['peak'])+' / '+n(v['moment']),n(v['force_rate']),series(v['speed']),series(v['acceleration']),series(v['jerk']),series(v['track']),percent(v['torque']),'通过' if v['scorer'] else '未通过'] for t,v in phy['physical'].items()])
for tag,res in phy['comparisons'].items():
    par(f'**{tag} 对 Scientific B 的历史非劣合同**　'+('通过。' if res['acceptance_pass'] else '未通过。')+'原比较器记录的失败项为 '+', '.join(res['failed_requirements'])+'。')
for tag,res in phy['host_comparisons'].items():
    par(f'**{tag} 对同机完整 B_nominal 的历史非劣合同**　'+('通过。' if res['acceptance_pass'] else '未通过。')+'未达项为 '+', '.join(res['failed_requirements'])+'。两组分别保留各自真实调度与任务时钟，绑定 CPU 的 B 未完成，无法另给同绑核的整任务非劣结论。')
par('人体矩阵和 Identifier ON 以 OFF 名义真实任务取得资格为前提。未取得时，注册人体的主机完成率、ON 的模型换代与性能均不可估计。历史 light-soft 和 heavy-stiff 的 RETURN 终点未完成记录保留；本轮没有扩大终点盒。')
matrix=read(root.parent/'single_layer_force_mpc_v01_pilot4_2/measurements/physical.json')['matrix']
table(['注册人体','历史 40 ms Scientific OFF','历史 ON','本轮 50 ms host'],[[v['case'],v['status'],v.get('historical_on') or '—','见名义试验' if i=='0' else '未进入门槛'] for i,v in matrix.items()])
par('## 8　七项 Check')
table(['Check','本轮判定','证据与边界'],[
 ['Mechanism','名义机制通过','50 ms M2、双轴 jerk、11 个停车入口、原加载反馈和唯一 owner 获实测；Anytime 会改变所选动作。'],
 ['Ability','Scientific 通过；host 见首段','原任务驻留与终点条件沿用，真实普通运动连续性由首写回执重建。'],
 ['Performance','见原评分及非劣合同','完整真实任务与同机 B_nominal 比较，Scientific 与 B_science 比较。'],
 ['Safety','保护机制有正反例，整套未通过','错模型/过期结果被拒，有限续行和加载保持有实写。单笔覆盖耗尽的试验不能兑现停车。'],
 ['Real-Time','通过' if qualified else '主资格未取得','分开计数请求、计算完成、按时交付、普通接管与 FAST 实写；原始年龄和漏格纳入判定。'],
 ['Human Identifier','OFF 已验证；ON 未取得','未取得 OFF 整任务实时资格前保留注册矩阵与模型换代门槛。'],
 ['Novelty','已实现并测量','在 B 唯一执行端上接入按真实分叉倒推的有限预算搜索、异步交付和可恢复的有限制动分叉。']])
par('## 9　剩余预算、工程取舍与归档')
pr=[(d/f'profile_sci_limit02e{s}.txt').read_text().splitlines()[0] for s in ('','_split')]
par('对 sci_limit02e 的真实 RETURN 失败快照重建原 waypoint 及 index，四次不受限复算耗时分别为 '+pr[0]+' ms。先细分再调用高精度核后为 '+pr[1]+' ms。两种运行均保留原 35 ms 预算用于 Scientific 验收。')
for t in list(dict.fromkeys([best,'host_repair05','host_repair08','host_repair09'])):
    x=aud[t];f=x['fast'];p=f['p']
    if not p:continue
    par(f'**{t} 的实测缺口**　FAST p95 相对 7.5 ms 超出 {n(max(0,p[1]-7.5))} ms；最差滚动均值相对 6 ms 超出 {n(max(0,f["roll"]-6) if f["roll"] is not None else None)} ms。'+(f'最后拒绝步的 host 时钟已超过旧回执期限 {n(x["lease_overrun_ms"][-1])} ms。' if x['lease_overrun_ms'] else '本次没有记录到原生步跨越单笔覆盖的请求。')+' '+cause(t,x)+'。')
par('repair12 复跑 repair09 的绑核配置；repair13–14 进一步复用同一传感格中相同 q 的名义净空值，以及完全相同的刚性几何常量，并只在原辨识采样分支消费时计算其输入力矩。OFF-only 复用保持原反馈、物理监测和扭矩控制计算。在完整 host 轨迹抽样上，两次求值的最大误差为 '+str(read(d/'cache_regression44.json')['maximum_error_m'])+' m。')
par('以 repair05 为例，第 143 号请求的分叉、worker 与 owner 各自有截止。owner 最终拒绝的旧扭矩覆盖比当时 host 时钟早 13.93 ms。即便减少求解时间，已经失去的当拍反馈服务仍需由原执行端兑现。短尾模型失配、源龄以及制动期间失去服务也不能换算为同一个“再给求解器几毫秒”。')
short=read(d/'shortfall44_final.json')
rows=[]
for t in ['host_nominal01','host_repair04','host_repair05','host_repair09','host_repair13','host_repair14']:
    failed=[v for v in short.get(t,[]) if v['actual_error']]
    if not failed:continue
    i=failed[-1]['id'];tr=[v for v in failed if v['id']==i]
    rows.append([t,i,n(tr[0]['actual_available_ms']),n(st.median(v['replay_first_deliverable_ms'] for v in tr)),n(st.median(v['over_ms'] for v in tr))])
table(['最后自然 worker 失约示例','请求','实际可算 ms','离线首个可交付包中位 ms','复算成本减实际预算 ms'],rows)
par('配对列用相同实测请求重放三次，禁止精化，只计算第一个合法包。负值表明独立回放有余量。在线还叠加工作队列、打包和主机调度，回放差额只用于归因。')
par('下一步有明确收益的是将已经验证的格点采样、末端适用域查询和原生写入回执的截止判断整合进 B 的原生提交路径，并对每笔写入拆分 owner 的上 CPU 时间、等待和必须补积分的步数。应先用储存的失败快照和同机 B 做 A/B，再消耗注册人体矩阵的实验成本。当前证据支持继续压缩原执行端长尾；尚不足以判定必须更换 WSL。仅当相同二进制、绑核和负载在 WSL 与候选系统下存在可重复的调度差异时，系统迁移的成本才有可归因的收益。')
par(f'证据根目录为 `{windows}/`。每次运行的源码和二进制在 `versions/<tag>.tgz`，请求、时钟、绑定运行源码及原生格回执在 `measurements/<tag>/`，B 及 Provider 物理记录在 `B/<tag>/`，Scientific 稠密轨迹、评分及状态在 `runs/<tag>/`。实际环境变量、容量和错误在根目录各 tag 日志中。最终源码包、只读核验记录和 SHA-256 清单随归档保存。')
dest=root/'Pilot_4.4_闭环验收报告.md'
dest.write_text('\n'.join(lines)+'\n',encoding='utf8')
(root/'figures').mkdir(exist_ok=True)
shutil.copyfile(figdir/'host44.png',root/'figures/host44.png')
shutil.copyfile(dest,d/dest.name)
