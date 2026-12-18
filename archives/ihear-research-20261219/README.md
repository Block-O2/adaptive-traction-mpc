# iHEAR Lab 研究快照

2026-12-19 · 纯软件仿真 · [研究历史](../../RESEARCH_HISTORY.md) · [上一版 BAT 四份报告](../bat-4b2-p1-20261219/README.md)

**工程研究使用 [spin](BAT-4B.2-P1/spin/controller.py)，对照为 [final](BAT-4B.1/final/controller.py) 和 [ca1](BAT-4B.1/baseline/cadence.py)。** spin 只改变 [lane.cpp 中的自旋条件](BAT-4B.2-P1/tables/final_spin.diff)。八对诊断中，仅 P19 迟到的首发由 51 段降至 2 段。独立严格完成由 0/8 升至 3/8，仍有五次拒绝。本快照不提供硬件控制入口。

## 独立核验

在此目录运行 `python3 -B verify.py`，使用 Python 3.10 以上标准库即可。程序会校验 [公开文件清单](SHA256SUMS)、源码差异、归档的启动摘要、58 次记录、科学评分、分组计数、四个策略摘要和 Q5 表。它不会启动仿真，也不会把保存的评分当作一次新的计分。检出时请保留 LF 行尾，如有自动转换可在干净目录以 `git -c core.autocrlf=false clone` 获取。

| 查阅内容 | 入口 |
|---|---|
| BAT 物理对照与实时性 | [任务评分](BAT-4B.1/tables/scores.csv)、[故障结果](BAT-4B.1/tables/final_faults.csv)、[配对](BAT-4B.2-P1/tables/pairs.csv)、[分相](BAT-4B.2-P1/tables/phases.csv)、[严格首拒](BAT-4B.2-P1/tables/strict.csv)、[逐次核验](BAT-4B.2-P1/tables/verification.csv) |
| 物理模型及底层代码 | [模型与配置](models/)、[执行和评分](scratch/engineering_repair_r2_n3/runtime/)、[P1 上层依赖](BAT-4B.2-P1/providers/) |
| 规划相关论文证据 | [D v6](reports/D-runtime-v6.md)、[Pilot 5](reports/Pilot-5.md)、[力项消融](reports/BAT-2C.md)、[ca1](reports/ca1.md)、[FGDW](reports/FGDW.md)、[协调干预](reports/L3-A.md) |
| 固定对照与残差学习 | [BL1.5](reports/BL1.5.md)、[BL2](reports/BL2.md)、[BL2-N](reports/BL2-N.md)、[BL2-ND](reports/BL2-ND.md)、[独立验证](BL2-N/analysis/panel.csv)、[R17v 复核](BL2-ND/analysis/reproduction.csv) |
| 策略与训练合同 | [种子与训练配置](BL2-N/protocol/formal.json)、[H 配置](BL2-N/protocol/h_formal.json)、[选模结果](BL2-N/protocol/frozen.json)、[权重](BL2-N/weights/) |

## 范围与限制

`models/stage3`、`stage4`、`stage5` 和 `models/local` 收录依赖清单中的项目自有 Python 实现与配置。源码保留相对目录，机器账户与专用盘符已替换为示例路径。报告是去除本机路径、外部图表引用的阅读版。研究工作树保有原版。公开配置去除了本机文件清单及派发队列。

本地运行还需要原版第三方模型、MuJoCo、原生扩展、冻结起始输入、评分参照及对应目录映射。详见 [软件版本](BAT-4B.2-P1/env/runtime.json)。本快照可独立核验表格、策略与源码差异，不能仅凭公开文件重跑完整物理实验。未发布第三方几何、许可未确认的移植实现、系统库、个人信息、原始轨迹、训练回放和优化器状态。

`BL2-N/weights` 中四份 NumPy 导出仅含已选策略的网络数组、中心、缩放与标准差。F 和 H 分别采用 68→2、36→4 的输入输出，入口见 [infer_n.py](BL2-N/infer_n.py) 与 [h_policy.py](BL2-N/h_policy.py)。BL2-N 的 B16 与 BAT 的工程基线分属不同对照，分数不能跨任务直接比较。
