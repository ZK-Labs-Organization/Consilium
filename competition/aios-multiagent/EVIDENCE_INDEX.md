# Consilium 赛题证据索引

[项目首页](../../README.md) · [演示手册](DEMO_RUNBOOK.md) · [复验协议](COMPETITION_EVALUATION.md)

## 现场协作与正确性

| 要核对的能力 | 证据入口 |
| --- | --- |
| 四种 Agent、自动派发、AIOS Kernel 与角色权限 | [接入实现](integration/AIOS_NATIVE_AGENT_FACTORY.md) · [Kernel 回执](validation_20261129/adaptive/conclusion/release-timing-02/kernel-status.json) · [任务分派与协作审计](validation_20261129/adaptive/conclusion/release-timing-02/collaboration-audit.json) |
| 三组问答与任务依赖 | 在现场配对包的串、并行 report 中核对 `messages` 的回复关联与证据版本，再核对 `events` 的任务时间。见下表。 |
| 最终根因与后置校验 | [工作台审计与模型候选](validation_20261215/REPORT.md) · [调用级身份及权限根因](validation_20261216/REPORT.md#独立权限双根因的现场取证) |
| 独立留出能力 | [16 例评测报告](validation_20261208/REPORT.md#双根因候选的证据校验) · [冻结输入](validation_20261208/root-verification/fresh/manifest.json) · [逐例评分](validation_20261208/root-verification/fresh/verified-score.json) |
| 协作是否带来增益 | [角色消融与框架对照](validation_20261208/REPORT.md) · [单 Agent 同证据对照](validation_20261127/same_evidence_comparison/REPORT.md) |

## 四槽麒麟现场配对

两类样本各一对。每臂四项取证、四次模型调用，通过双根因、三组复核和只读约束。先核对原始包中的 `pairs/protocol.json` 与 `pairs/summary.json`，再查看两臂回执和推理端槽位日志。

| 样本 | 串行 | 并行 | 缩时 | 原件 |
| --- | ---: | ---: | ---: | --- |
| 缺失＋非目录 | 22.20 秒 | 15.28 秒 | 31.18% | [原始配对](validation_20261216/ollama-four-slot-accepted-pair.zip) |
| 缺失＋权限拒绝 | 22.38 秒 | 21.37 秒 | 4.49% | [原始配对](validation_20261216/ollama-four-slot-h17b51cb7b2-pair.zip) |

权限样本另做了一对默认并行取证复验。取消服务优先等待后，双根因及三组复核两侧均通过，耗时从 **23.28 秒到 14.12 秒**，节时 **39.35%**。该对单独归档并保留原对数据。[阶段分析](validation_20261216/REPORT.md#权限样本取消服务优先等待的配对) · [原始配对](validation_20261216/ollama-h17-parallel-collection-pair.zip)

[阶段分析和失败记录](validation_20261216/REPORT.md) · [归档校验值](validation_20261216/checksums.json)

## 历史批次及环境

- 旧麒麟严格评分实验为 6 对中 5 对有效，有效配对缩时中位数 3.6%。[历史现场记录](validation_20261208/REPORT.md#六对正式现场复测)
- 11 月 7 日工作台历史基准使用固定场景回放，三个场景各十对。[历史 T5 汇总](validation_20261107/T5_benchmark/statistics/summary.json)
- [参赛冻结和演示彩排](validation_20261129/submission-rehearsal/REPORT.md) · [早期版本性能口径审计](validation_20261129/metric-audit/README.md) · [跨环境证据](validation_20261129/CROSS_ENVIRONMENT.md) · [公开数据子集](PUBLIC_DATASETS.md)

银河麒麟 V11 LoongArch64 运行现场取证后端，WSL2 运行 AIOS，Windows 运行本地 Ollama。现场取证、固定回放、独立冻结留出分别引用各自的实验协议。

## 本地轻量验证

GitLab CI 接入准备阶段以同一容器镜像完成本地验证。Python 编译、Shell 脚本和 JavaScript 语法检查通过；评分、配对统计、回执汇总的 9 项现有单元测试全部通过；当时核对了 72 处本地引用和 34 份证据校验值。测试读取固定数据和已归档回执，模型调用为零。记录对应验证分支的本地检查，另有 [GitLab 流水线记录](https://gitlab.eduxiji.net/T2026500849912657/project3328599-415726/-/pipelines/18899)。

## 实验台账

[EXPERIMENT_LEDGER.csv](EXPERIMENT_LEDGER.csv)是所有类别共用的 UTF-8 CSV。本次核对全部 97 个历史入口，从其中 55 个入口补录 90 条量化结果及 59 条失败明细。各入口的核对状态与对应条目 ID 见索引行的 `note`。逐次模型输出和完整失败记录留在各批归档。

- 每个新批次或实验臂追加一条 `kind=batch`，填写唯一 ID、指标、单位、总数、通过数、状态和证据路径。ZIP 内的具体回执位置写到 `member`。
- 可从原始回执核实的失败用 `kind=failure` 留档，并在 `note` 记录原因、所属批次及用例或配对。批次分母已经包含其失败子集，统计运行量时只使用批次记录。无效配对保留在原分母，缩时中位数只采用通过的配对。
- 原始运行用运行 ID 去重。成对计时按配对号和两臂的原始回执核对。策略对照将逐例原始调用和事件与评分匹配，同一推理重评分或重打包时沿用已有条目。固定回放、严格现场配对、探索计时、独立诊断及本地验证保留各自的协议和分母。共享输入的重复实验可以说明波动，样本范围按原实验记录。
- `kind=index` 保留报告、汇总、关联批次和暂缺原始回执的入口。汇总派生记录与重复回执只作追溯。旧的现场探测若缺严格根因评分，登记为探索计时，严格现场节时图按 `live_timing` 绘制。

更新 CSV 后，用已有的 Matplotlib 环境生成图表。Windows 可传入 `--font "C:/Windows/Fonts/msyh.ttc"`，Linux 可使用已安装的 Noto Sans CJK 字体。此命令仅读取 CSV。

```bash
python competition/aios-multiagent/tools/plot_experiment_ledger.py
```
