# Consilium

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-2563eb?style=flat-square)](LICENSE)
[![Docs: CC BY-SA 4.0](https://img.shields.io/badge/Docs-CC_BY--SA_4.0-435563?style=flat-square)](LICENSE-docs.md)
[![Linux validation: Kylin V11](https://img.shields.io/badge/Linux_validation-Kylin_V11-127a6b?style=flat-square)](competition/aios-multiagent/validation_20261216/REPORT.md)
[![Test evidence: archived](https://img.shields.io/badge/Test_evidence-archived-127a6b?style=flat-square)](competition/aios-multiagent/EVIDENCE_INDEX.md)

**基于 AIOS 的 Linux 只读协作诊断工作台**

Consilium 面向 Linux 服务启动失败、跨域证据冲突和主机运维排查。它把取证任务分给磁盘、日志、服务和安全四类 Agent，协调三组跨角色问答，再根据现场证据核验模型提出的根因。报告保留失败操作、实际阻断对象、证据引用和运行轨迹，供运维人员复核。

[初赛技术文档（Word）](competition/aios-multiagent/docs/preliminary/陕西机电职业技术学院初赛技术文档.docx) · [作品进展汇报（PPT）](competition/aios-multiagent/docs/preliminary/陕西机电职业技术学院-作品进展汇报.pptx)

[启动工作台](competition/aios-multiagent/DEMO_RUNBOOK.md#工作台进程未启动时) · [答辩演示](competition/aios-multiagent/DEMO_RUNBOOK.md#2-工作台演示顺序) · [赛题证据索引](competition/aios-multiagent/EVIDENCE_INDEX.md) · [复验协议](competition/aios-multiagent/COMPETITION_EVALUATION.md)

## 功能概览

| 能力 | 实现 |
| --- | --- |
| 现场诊断 | 输入目标服务或选择跨域取证。适配器从 Linux 后端获取磁盘、日志、systemd 和访问策略证据。 |
| 多智能体协作 | 按任务对象、风险和证据缺口调度角色。固定赛题流程含四项取证和三组问答，复核按各自证据依赖启动。 |
| 推理与预算 | 通过 Cerebrum SDK 和 AIOS Kernel 调用本地模型。协调器记录模型、工具和词元预算，按需启用第二模型。 |
| 根因校验 | 将模型候选与本次调用的失败操作及路径元数据核对。缺少证据时保留待查；权限故障同时核对实际执行身份。 |
| 运行审计 | 展示任务时序、提问与回复、工具调用、候选及校验结果，支持导出完整 JSON 审计。 |

Consilium 执行只读取证与诊断。现场 EROFS 场景仍待接入只读挂载观测。固定演练、现场诊断和历史回放分别标注来源。

## 工作台预览

![Consilium 工作台回放，展示四类角色、任务时序和权限双根因的证据校验](competition/aios-multiagent/docs/readme/workbench-replay.png)

图中回放的是麒麟现场权限双根因配对的并行侧真实回执。工作台可从结论追溯到证据及三组复核。[现场回执](competition/aios-multiagent/validation_20261216/ollama-h17-parallel-collection-pair.zip) · [工作台启动说明](competition/aios-multiagent/DEMO_RUNBOOK.md)

## 系统架构

![Consilium 整体架构，包含工作台、协调器、四类 Agent、Cerebrum、AIOS Kernel、本地推理、Linux 后端和证据校验](competition/aios-multiagent/docs/readme/architecture.png)

**Consilium 工作台是参赛界面。** 工作台由 FastAPI 提供，Python 协调器负责业务任务图、证据依赖和根因校验。Cerebrum SDK 将角色工作项提交给 AIOS Agent Factory，隔离进程执行工作项；AIOS Kernel 负责模型与工具调用以及访问范围。ThreshCore Java 后端提供 Linux 只读工具，本地 Ollama 提供模型推理。现场受测部署使用麒麟 V11 LoongArch64 来宾、Ubuntu WSL2 和 Windows 宿主。 [AIOS 接入与职责](competition/aios-multiagent/integration/AIOS_NATIVE_AGENT_FACTORY.md)

一条典型故障链如下。

1. **取证。** 服务 Agent 读取目标单元状态与当前 InvocationID；磁盘、日志和安全 Agent 提供各自范围内的信息。权限错误的调用级证据同时包含进程实际身份和可核对的路径链。
2. **复核。** 磁盘与日志、日志与服务、服务与安全各发起一组问答。回执记录问题与回复的关联，以及双方引用的证据版本。
3. **发布。** 后置校验只核验模型已经给出的候选。失败操作与阻断对象一一对应时才发布根因，报告一并保留原始候选和校验记录。[策略与切换条件](competition/aios-multiagent/integration/ADAPTIVE_SCHEDULER.md)

## 快速开始

### 固定案例复现

从仓库根目录在 Linux 或 WSL2 运行。准备 Python 3.10、Git、curl、iproute2 和可达的 Ollama `qwen2.5:7b` 端点。Windows 宿主运行模型时，将 `AIOS_OLLAMA_HOST_OVERRIDE` 设置为实际 WSL 网关及隔离端口。输出目录须尚未创建。[依赖与端口说明](competition/aios-multiagent/ENV_CHECKLIST.md)

~~~bash
export AIOS_REPRO_EVIDENCE_ROOT="$PWD/../consilium-replay-01"
bash competition/aios-multiagent/scripts/repro.sh --fixture
~~~

完成后查看输出目录的 `workflow/report.json`，核对四个角色、任务时间、三组问答，以及最终评分及连接的原始审计。

### 工作台与现场取证

按演示手册准备隔离 Linux 后端、普通测试账号和获准读取的日志路径。启动 AIOS Kernel 与工作台后打开 [本地 Consilium 工作台](http://127.0.0.1:8766/)。在工作台选择「Linux 自适应诊断」，或打开「历史记录」回放。现场重现的后端地址、证书、日志路径、真值清单和四槽门槛见复验协议。 [工作台启动](competition/aios-multiagent/DEMO_RUNBOOK.md#工作台进程未启动时) · [麒麟现场命令](competition/aios-multiagent/COMPETITION_EVALUATION.md#四真实双根因与串并行)

## 测试与实测

### 本地轻量验证

| 检查 | 本地结果 |
| --- | --- |
| 代码检查 | Python 编译检查、Shell 脚本语法检查、工作台 JavaScript 语法检查通过 |
| 轻量测试 | 9/9 项通过，覆盖场景评分、失败计入分母、配对统计和回执合并 |
| 证据引用 | 当轮核对 72 处本地路径与标题引用、34 份证据校验值 |

这是接入准备阶段在本机执行的验证记录。检查重用已归档证据，模型调用为零。[本地验证口径与记录](competition/aios-multiagent/EVIDENCE_INDEX.md#本地轻量验证)

### 麒麟现场串并行对照

![麒麟现场配对测试图，三对的串并行耗时与相对节时，标出 20% 赛题目标](competition/aios-multiagent/docs/readme/live-benchmark.png)

| 故障组合与配置 | 串行 | 并行 | 节时 | 回执 |
| --- | ---: | ---: | ---: | --- |
| 缺失＋非目录，四槽 | 22.20 秒 | 15.28 秒 | **31.18%** | [严格配对](competition/aios-multiagent/validation_20261216/ollama-four-slot-accepted-pair.zip) |
| 缺失＋权限拒绝，四槽且启用服务优先 | 22.38 秒 | 21.37 秒 | **4.49%** | [严格配对](competition/aios-multiagent/validation_20261216/ollama-four-slot-h17b51cb7b2-pair.zip) |
| 缺失＋权限拒绝，四槽且使用默认并行取证 | 23.28 秒 | 14.12 秒 | **39.35%** | [严格配对](competition/aios-multiagent/validation_20261216/ollama-h17-parallel-collection-pair.zip) |

每行各一对，两侧均使用四次只读取证和四次模型调用，并通过双根因核验及三组有效复核。权限样本的两对使用同一故障组合，分别启用和关闭服务优先等待。39.35% 是该配置下的单对结果。取证阶段存在波动，跨样本及多轮稳定性仍待扩展。 [阶段分析和原始记录](competition/aios-multiagent/validation_20261216/REPORT.md)

### 正确率、回归与复现

| 验证 | 结果及适用范围 |
| --- | --- |
| 独立冻结留出 | 最终报告 **13/16** 严格通过，双根因 **6/8**。冻结输入、独立真值和逐例评分一并留档。 [逐例评分](competition/aios-multiagent/validation_20261208/root-verification/fresh/verified-score.json) |
| 早期麒麟严格配对 | **5/6** 为有效配对，有效配对的节时中位数为 **3.6%**。 [独立批次报告](competition/aios-multiagent/validation_20261208/REPORT.md#六对正式现场复测) |
| T3 现场故障注入 | 11 月 7 日 **9/10** 次工作流通过。保留一例服务角色输出校验失败的原始回执。 [逐例记录](competition/aios-multiagent/validation_20261107/T3_host_injection/202611070003/scores/summary.json) |
| T4 角色权限隔离 | **2/2** 次跨角色取证返回 HTTP 403，拒绝请求未进入后端取证。 [权限回执](competition/aios-multiagent/validation_20261125/phase2_live_integration/t4_single_role_scope_current_bb71be554c77/t4/t4_access_control.json) |
| 工作台后置证据校验 | 12 月 15 日麒麟现场三类验收 **3/3**，覆盖独立双根因、健康目标和证据不足。 [现场验收](competition/aios-multiagent/validation_20261215/live-smoke/contest-smoke-summary.json) |
| 历史工程回归 | 12 月 9 日批次记录 Maven 验证、**54 项 Python 测试**、工作台脚本检查和麒麟三类现场冒烟。 [环境与回执](competition/aios-multiagent/validation_20261209/REPORT.md) |
| 赛题可核查项 | AIOS 接入、角色权限、任务依赖、三组问答、严格评分与原始日志。 [统一证据索引](competition/aios-multiagent/EVIDENCE_INDEX.md) |

复算现场配对时，打开压缩包的 `pairs/protocol.json`、`pairs/summary.json` 和两份逐臂回执。先核对同一输入、四项工具动作、四次模型调用、两处根因和三组复核，再按 `1 − 并行耗时 ÷ 串行耗时` 计算节时。 [归档校验值](competition/aios-multiagent/validation_20261216/checksums.json)

### 实验台账与失败记录

![实验台账汇总，左侧显示有效现场配对节时，右侧按实验口径显示量化条目状态](competition/aios-multiagent/docs/readme/experiment-ledger.png)

[实验台账 CSV](competition/aios-multiagent/EXPERIMENT_LEDGER.csv)已经逐项核对 **97 个历史入口**，共保留 **112 条量化记录、64 条失败明细**。失败明细可以是量化记录的子集，报告索引只供追溯。不同实验分别保留原分母，同一输入的多次运行按执行次数记录。

- **固定场景回放**：11 月 25 日双根因压力场景的两个历史批次分别为 **0/10** 和 **10/10**。通过批次的配对缩时中位数为 **33.34%**。 [先前批次](competition/aios-multiagent/validation_20261125/phase2_live_integration/current_benchmark_10pair_8a6be16_retry/benchmark-summary.json) · [通过批次](competition/aios-multiagent/validation_20261125/phase2_live_integration/current_benchmark_10pair_reviewguard_candidate/benchmark-summary.json)
- **框架对照**：冻结观测的 6 个输入各重复 3 次。Consilium **4/18**，LangGraph 和 AutoGen 各 **6/18**。该对照使用同模型、同观测和直接推理调用，覆盖范围限于冻结输入下的诊断结论。 [实验协议](competition/aios-multiagent/validation_20261208/framework/protocol.json) · [逐例评分](competition/aios-multiagent/validation_20261208/framework/score.json)

后续实验继续追加到同一张表，并用 CSV 重新生成图表。 [字段、去重口径与图表生成](competition/aios-multiagent/EVIDENCE_INDEX.md#实验台账)

## 仓库结构

| 路径 | 内容 |
| --- | --- |
| [web](competition/aios-multiagent/web/) | Consilium 工作台页面、样式和交互 |
| [integration](competition/aios-multiagent/integration/) | 协调器、角色进程、证据校验、Kernel 接入和工作台 API |
| [adapter](competition/aios-multiagent/adapter/) | ThreshCore Linux 只读取证 API 客户端 |
| [scripts](competition/aios-multiagent/scripts/) · [fixtures_v2](competition/aios-multiagent/fixtures_v2/) | 运行脚本、固定场景和复现入口 |
| [src](src/) | Java 后端取证工具、权限配置和测试 |
| [证据索引](competition/aios-multiagent/EVIDENCE_INDEX.md) | 现场报告、原始回执、留出结果、历史性能和数据来源 |

2026 年全国大学生计算机系统能力大赛 · 操作系统设计赛 · 中西部与华南区域赛功能挑战赛道 · proj4。陕西机电职业技术学院「走到哪算哪」队，赵文凯、张恩予、刘孜璇。

代码采用 [Apache-2.0](LICENSE)，文档采用 [CC BY-SA 4.0](LICENSE-docs.md)。[第三方说明](NOTICE) · [贡献说明](CONTRIBUTING.md)
