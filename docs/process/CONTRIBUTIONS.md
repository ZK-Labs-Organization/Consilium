# Consilium 的来源与开发记录

## 代码从哪里来

团队在前期 ThreshCore 项目中已实现受控执行与 Linux 取证。本届要解决的问题是多角色如何共享同一轮证据、发现彼此判断中的缺口，并在两处故障并存时给出可核对的诊断。源码归属及上游许可见 [NOTICE](../../NOTICE)。

| 范围 | 来源与本届改动 | 核查入口 |
| --- | --- | --- |
| Java 取证服务 | 复用原工具与权限框架。本届补充日志只读取证、服务实际执行身份与路径链，保留原包名及环境变量以兼容接口。 | [后端源码](../../src/) · [现场记录](../../competition/aios-multiagent/validation_20261216/REPORT.md) |
| 浏览器工作台 | 旧界面已从主分支移除。Consilium 展示任务依赖、角色问答、结论和审计记录。 | [工作台](../../competition/aios-multiagent/web/) |
| 角色与调度 | AIOS 和 Cerebrum 来自上游。团队在应用层实现角色分工、观测依赖调度、调用预算与角色权限检查。 | [调度策略](../../competition/aios-multiagent/integration/ADAPTIVE_SCHEDULER.md) · [接入说明](../../competition/aios-multiagent/integration/AIOS_NATIVE_AGENT_FACTORY.md) |
| 证据和评测 | 将模型候选对应到同一次调用的失败操作，保留未通过案例。对照时固定输入、工作量和评分规则。 | [后置校验器](../../competition/aios-multiagent/integration/evidence_verifier.py) · [复验协议](../../competition/aios-multiagent/COMPETITION_EVALUATION.md) |

[早期原型](../../experiments/aios-cerebrum-mvp/) 用于验证 AIOS 与 Cerebrum 接入可行性。当前参赛入口、运行依赖与部署位置见[工作台架构](../../README.md#系统架构)。

## 开发里程碑

以下按已有提交回溯。可在仓库根目录执行 `git show --stat 提交号` 查阅改动。[早期实施方案](团队实施方案_2026-11-04.md)记录的是当时的计划，实际交付以代码和回执为准。

| 阶段 | 任务 | 关联提交 |
| --- | --- | --- |
| 基线与原型 | 纳入前期后端及原界面，接入四智能体并归档 T1–T6 原始记录 | `c1d3dc7` · `fe2756d` · `2d9b355` |
| 参赛工作台 | 实现诊断与审计入口，移除旧运维界面 | `2277edd` · `2c92427` |
| 诊断评测 | 冻结麒麟观测和干预记录，独立留出复验，接入工作台后置校验 | `3be1448` · `2e7e6f1` · `c5886ca` |
| 权限故障 | 补充调用级身份和路径证据，分别归档服务优先和并行取证的配对 | `7b6e3e3` · `0a2ef57` · `ea86511` |
| 交付 | 核对历史台账，收录初赛技术文档和汇报材料 | `5cab569` · `12fdcba` |

## AI 辅助开发与人工复核

开发过程中使用 Codex 辅助编写和修改代码、排查问题、整理实验记录与撰写文档。团队提出双根因与三组有效复核的验收要求，限定相同输入、模型调用次数和评分规则，并要求保留失败样本。现有记录无法按代码行划分人机贡献，也没有逐项人工签字记录。

运行时的本地模型负责提出候选、回答跨角色问题。程序按现场证据核验候选，评分器再按独立真值判断结果。人工抽查可按以下顺序进行。

1. 在[权限样本回执](../../competition/aios-multiagent/validation_20261216/ollama-h17-parallel-collection-pair.zip)中逐条比对 `operation_path`、`errno` 与 `path`，检查账号能否穿越父目录。
2. 在 `messages` 中沿 `reply_to` 找到原问题，检查三组回复引用的证据版本。分别核对回复是否有效和最终根因是否正确。
3. 对照两侧工作量和计时。打开[独立留出评分](../../competition/aios-multiagent/validation_20261208/root-verification/fresh/verified-score.json)与[实验台账](../../competition/aios-multiagent/EXPERIMENT_LEDGER.csv)，检查未通过样本是否仍在分母内。
