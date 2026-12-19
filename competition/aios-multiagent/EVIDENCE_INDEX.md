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
