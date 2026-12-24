from core import *
get=lambda n:pd.read_csv(out/(n+'.csv'))
md=['# MF-0 定量附表','', '由 appendix.py 读取同一轮原始复算结果生成。符号、匹配条件与非独立性见[研究报告](报告.md)。','','## 1　同轨迹评分','', '每条轨迹内部先按时间加权，再对轨迹等权。力用 N，力矩用 N·m，积分各乘 s。均力 MAE 是逐轨迹均值与实测之差取绝对值后再平均，逐点 MAE 先取绝对值再作时间平均。各组时长不一，不可用前两列相除推回全体平均时长。','', 'actual 使用已走过的状态，issued 使用事后收集的已发参考。refresh_M0 每个服务边界都读当拍测量，其实测对照限同一子集。']
def put(cols,rows):
 md.extend(['','|'+'|'.join(cols)+'|','|'+'|'.join(['---']+['---:']*(len(cols)-1))+'|'])
 for row in rows:
  assert len(row)==len(cols)
  md.append('|'+'|'.join(str(i) for i in row)+'|')
 md.append('')
def fmt(a,n=2):return '—' if pd.isna(a) else f'{a:.{n}f}'
p=get('phase');u=get('by_phase')
for phase in ['OUTBOUND','HOLD','RETURN','MOVE','TASK']:
 md.append('### '+phase)
 rows=[]
 for label in ['native',*['actual_'+k for k in KINDS],*['issued_'+k for k in KINDS],'paired_native','refresh_M0']:
  if label=='paired_native':
   t=p[(p.phase==phase)&p.id.isin(p[p.channel=='refresh_M0'].id)&(p.channel=='native')]
   rows.append(['M0 子集实测',len(t),fmt(t.F.mean()),fmt(t.JF.mean()),'—','—','—',fmt(t.M.mean()),fmt(t.JM.mean()),'—']);continue
  a=u[(u.phase==phase)&(u.channel==label)].iloc[0]
  rows.append([label,a.n,*[fmt(a[b]) for b in ['meanF','meanJF','mae_avg_F','mae_JF','mae_series','meanM','meanJM','mae_JM']]])
 put(['输入与模型','轨迹','均力','力积分','均力 MAE','力积分 MAE','逐点 MAE','均矩','矩积分','矩积分 MAE'],rows)
md+=['## 2　排序与遗憾','', '每格为人体等权正确率百分数 / 平均遗憾。分子、分母按人内配对先平均，遗憾单位沿用该指标。无过线配对留空。任务标签与归组详见 [links](data/links.csv) 和 [task_summary](data/task_summary.csv)。B_P5 表示正式 B 与相应 P5 受力臂比较。各设计间共享人体或基线。']
s=get('task_summary')
for metric,title in [('F','均力 N'),('JF','力积分 N·s')]:
 md.append('### '+title)
 rows=[]
 for design in ['W1','P5','B_P5','historical_D','B19','P3','P3.1','P4']:
  for h in ['OUTBOUND','HOLD','RETURN','MOVE','TASK']:
   sub=s[(s.design==design)&(s.phase==h)&(s.metric==metric)].set_index('model')
   a=sub.loc['time']
   def cell(k):
    z=sub.loc[k]
    return f'{z.hit*100:.1f} / {z.regret:.3f}' if z.kept else '—'
   rows.append([design,h,f'{a.kept}/{a.total}',a.people,*[cell(k) for k in ['time','pickArm']+['actual_'+k for k in KINDS]]])
 put(['设计','阶段','实质/全部','有效人体','时长','固定选 arm',*KINDS],rows)
md+=['## 3　同态分叉','', '每格为根均正确率百分数 / 预测最优臂的平均实测遗憾 N。每根只用至少两条不同轨迹且存在实质差额的候选池。全部列为事后真实状态。阈值 0.05 N。cross_forks 与 grid_forks 共享根，不能相加。']
s=get('fork_summary')
rows=[]
for (fam,h),z in s[s.threshold==.05].groupby(['family','ms']):
 a=z.iloc[0];v=z.set_index('model')
 rows.append([fam,h,a.roots,f'{a.retained}/{a.total}',*[f'{v.loc[k].hit*100:.1f} / {v.loc[k].best_regret:.3f}' if a.roots else '—' for k in KINDS]])
put(['分组','ms','根','实质/去重后',*KINDS],rows)
md+=['## 4　微基准全表','', '耗时为 μs。n=0 对应一次 L0 建表。source 是原 batch，sourceM0 额外加同拍残差。峰值为单独一次 tracemalloc 可见的新增分配，非进程 RSS，不含常驻表和输入。原始计时见 [latency_raw](data/latency_raw.csv)。']
put(['模型','n','次数','median','p95','p99','最大','峰值 B','输出 B'],[[x.model,x.n,x.repeats,*[fmt(a,3) for a in (x.median_us,x.p95_us,x.p99_us,x.max_us)],x.peak_bytes_traced,x.out_bytes] for x in get('timing').itertuples()])
Path('定量附表.md').write_text('\n'.join(md)+'\n')

