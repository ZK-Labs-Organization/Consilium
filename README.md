# Consilium · 基于 AIOS 的 Linux 多智能体诊断工作台

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-2563eb?style=flat-square)](LICENSE)
[![Docs: CC BY-SA 4.0](https://img.shields.io/badge/Docs-CC_BY--SA_4.0-435563?style=flat-square)](LICENSE-docs.md)
[![Linux validation: Kylin V11](https://img.shields.io/badge/Linux_validation-Kylin_V11-127a6b?style=flat-square)](competition/aios-multiagent/validation_20261216/REPORT.md)
[![Test evidence: archived](https://img.shields.io/badge/Test_evidence-archived-127a6b?style=flat-square)](competition/aios-multiagent/EVIDENCE_INDEX.md)
[![本地轻量测试 9/9](https://img.shields.io/badge/local_tests-9%2F9-127a6b?style=flat-square)](#本地轻量验证)

一次服务启动同时报出“文件不存在”和“权限不足”。哪个目录缺失了？服务进程又在哪一级目录被拒绝？

Consilium 让磁盘、日志、服务和安全四个 Agent 并行取证，交叉复核模型的判断。工作台把每条根因关联到**本次启动的失败操作、错误码和实际阻断位置**。证据不足时交给人工复核，全程只读。

[初赛技术文档（Word）](competition/aios-multiagent/docs/preliminary/陕西机电职业技术学院初赛技术文档.docx) · [作品进展汇报（PPT）](competition/aios-multiagent/docs/preliminary/陕西机电职业技术学院-作品进展汇报.pptx)

[赛题对照](#赛题要求对照) · [系统架构](#系统架构) · [双根因案例](#一次启动失败两个独立根因) · [协作消融](#多智能体协作消融) · [并行性能](#麒麟现场串并行对照) · [离线复验](#一条命令离线复验)

[启动工作台](competition/aios-multiagent/DEMO_RUNBOOK.md#工作台进程未启动时) · [答辩演示](competition/aios-multiagent/DEMO_RUNBOOK.md#2-工作台演示顺序) · [赛题证据索引](competition/aios-multiagent/EVIDENCE_INDEX.md) · [复验协议](competition/aios-multiagent/COMPETITION_EVALUATION.md)

## 赛题要求对照

**proj4 · 智能体操作系统中的多智能体协作技术**　以 Linux 服务启动失败为例，一次启动可能同时遇到路径缺失和权限拒绝。诊断既要找到两处阻断位置，也要能说明每个结论来自哪次调用。

| 赛题关注点 | Consilium 的实现与实测 | 核查入口 |
| --- | --- | --- |
| Linux、AIOS 与端侧 7B/8B 模型 | 在 Linux 上通过 Cerebrum SDK 提交角色任务，AIOS Kernel 处理工具与模型请求。四槽实验使用本地 Qwen2.5-7B。 | [AIOS 接入](competition/aios-multiagent/integration/AIOS_NATIVE_AGENT_FACTORY.md) |
| 至少四类智能体、四项可并行任务 | 根据任务对象、角色能力和访问范围，分别派发磁盘、日志、服务与安全策略取证。 | [调度策略](competition/aios-multiagent/integration/ADAPTIVE_SCHEDULER.md) · [协调器](competition/aios-multiagent/integration/adaptive_workflow.py) |
| 至少三对异类智能体双向交互 | 磁盘与日志、日志与服务、服务与安全分别提问和回复，记录消息关联与证据版本。 | [三组问答](#三组复核各查了什么) |
| 执行顺序与任务依赖 | 每组复核等所需观测到齐后启动。发布前核对本次调用、失败操作和路径证据。 | [工作流](competition/aios-multiagent/integration/live_workflow.py) · [校验器](competition/aios-multiagent/integration/evidence_verifier.py) |
| 正确完成复杂任务 | 独立留出集严格通过 **13/16**，其中双根因全部命中 **6/8**。 | [逐例评分](competition/aios-multiagent/validation_20261208/root-verification/fresh/verified-score.json) |
| 相对多智能体串行节时至少 20% | 四槽现场三对均通过双根因和三组复核。**2 对达到节时目标，1 对未达到**。 | [配对结果](#麒麟现场串并行对照) · [原始记录](competition/aios-multiagent/validation_20261216/REPORT.md) |

## 项目来源与本届贡献

团队沿用前期 ThreshCore 的 Java 取证后端，旧运维界面已移除。本届开发的 Consilium 工作台负责四角色协作、按证据依赖调度、双根因校验和配对评测。[贡献边界、开发过程与 AI 使用说明](docs/process/CONTRIBUTIONS.md) · [源码来源](NOTICE)

本届围绕两个问题设计验证。通过[角色消融](#多智能体协作消融)观察协调消息能否减少漏判。再用[独立留出集](#后置校验能改善诊断吗)检查相同模型输出经过证据校验后，能否定位到实际阻断对象。

## 系统架构

![Consilium 整体架构，包含工作台、协调器、四类 Agent、Cerebrum、AIOS Kernel、本地推理、Linux 后端和证据校验](competition/aios-multiagent/docs/readme/architecture.png)

| 部署位置 | 组件与职责 |
| --- | --- |
| Ubuntu WSL2 | FastAPI 提供 Consilium 工作台。Python 协调器管理任务依赖、预算和证据版本，相关观测到齐后即可启动对应复核。 |
| Ubuntu WSL2 | Cerebrum SDK 向 AIOS Agent Factory 提交角色工作项，由隔离进程执行。AIOS Kernel 处理模型与工具请求，限制各角色的访问范围。 |
| 银河麒麟 V11 · LoongArch64 来宾系统 | ThreshCore Java 后端提供磁盘、日志、systemd 服务和访问策略的只读取证接口。 |
| Windows 宿主机 | Ollama 提供本地推理。下方四槽实验使用 Qwen2.5-7B。 |

浏览器只访问工作台 API。现场取证通过 AIOS 角色权限检查后，由 Python 适配器调用 Java 后端。根目录 [Maven 配置](pom.xml) 用于构建后端，[Compose 文件](docker-compose.yml) 只定义 MySQL 和 Qdrant。离线复验和固定案例均无需启动这两个容器。

[AIOS 接入与职责](competition/aios-multiagent/integration/AIOS_NATIVE_AGENT_FACTORY.md) · [任务调度与预算策略](competition/aios-multiagent/integration/ADAPTIVE_SCHEDULER.md) · [环境与端口](competition/aios-multiagent/ENV_CHECKLIST.md)

## 工作台预览

### 一次启动失败，两个独立根因

银河麒麟 V11 隔离环境中的 `consilium-h17b51cb7b2.service` 启动失败。两条报错都指向文件，沿路径逐级核对后，两处故障都发生在上级目录。

| 服务尝试访问的路径 | 系统返回 | 现场证据支持的根因 |
| --- | --- | --- |
| `snapshots/manifest.json` | `ENOENT`（2） | 上级目录 `snapshots` 缺失，路径解析在这里中断。 |
| `secrets/config` | `EACCES`（13） | 服务的实际运行账号无权穿越 `secrets` 目录，访问在到达配置文件前就被拒绝。 |

![麒麟权限样本的并行回执回放，展示工作台中的双根因、角色时序和复核记录](competition/aios-multiagent/docs/readme/workbench-replay.png)

图中为[权限样本的现场回执回放](competition/aios-multiagent/validation_20261216/ollama-h17-parallel-collection-pair.zip)。打开压缩包里的 `pairs/pair-01-w4.json`，可在 `final.evidence_chain` 逐条对照请求路径 `operation_path` 和阻断位置 `path`。

### 三组复核各查了什么

| 交叉复核 | 核对的问题 | 本例并行回执中的回答 |
| --- | --- | --- |
| 磁盘 → 日志 | 磁盘压力能否解释日志异常？ | 回复指出权限异常，未提出磁盘根因。 |
| 日志 → 服务 | 报错能否对应到本次服务退出？ | 回复列出两条访问路径，分别关联文件缺失和权限拒绝。 |
| 服务 → 安全 | 哪一级路径阻断了操作？ | 回复给出缺失目录候选，权限问题仍需核对实际执行身份。 |

**三组有效回复和两条根因分别验收。** 协调器检查问题与回复的关联及证据版本。[后置校验器](competition/aios-multiagent/integration/evidence_verifier.py) 再把模型候选与同一次启动（`InvocationID`）的失败操作、错误码及完整路径链逐项匹配。权限判断还要核对进程的有效身份。校验过程无需额外调用模型，报告保留原始候选和核验结果。

## 测试与实测

### 多智能体协作消融

**给专员增加协调消息后，严格通过数从 26/48 提高到 31/48。** 两组各调用模型 96 次，工具各调用 192 次。逐次配对比较，协调组有 5 次由错转对，0 次由对转错，43 次结果相同。双根因全部命中从 3/24 提高到 7/24。

![三轮严格通过数依次为 24/48、26/48、26/48、31/48，双根因命中依次为 0/24、2/24、3/24、7/24](competition/aios-multiagent/docs/readme/collaboration-ablation.png)

每轮使用同一批 16 个冻结案例，其中 8 个包含两个根因。三轮共 48 次预测，独立案例仍为 16 个。强单智能体组只调用模型 48 次，因此判断协调消息的作用时，优先比较图中最后两组。三轮都答对的案例从 8 个增加到 10 个，仍有 6 个案例未能稳定通过。

[三轮汇总](competition/aios-multiagent/validation_20261208/ablation/three-round-aggregate.json) · [实验协议](competition/aios-multiagent/validation_20261208/ablation/protocol.json) · [第一轮](competition/aios-multiagent/validation_20261208/ablation/score.json) · [第二轮](competition/aios-multiagent/validation_20261208/ablation/repeat-02/score.json) · [第三轮](competition/aios-multiagent/validation_20261208/ablation/repeat-03/score.json)

### 后置校验能改善诊断吗

在另一批 **16 个独立冻结样本**上，复用同一批模型输出，按同一份独立真值评分。加入后置校验后，严格通过数从 **7/16 提高到 13/16**，双根因从 **0/8 提高到 6/8**。健康目标和证据不足两组的判定保持正确。

![独立留出集校验前后对照，健康目标均为 4/4，证据不足均为 2/2](competition/aios-multiagent/docs/readme/verification-holdout.png)

仍有 **3 例未通过**，其中 2 例为双根因。现场只读挂载错误（`EROFS`）仍需补充挂载状态观测。[前后对照](competition/aios-multiagent/validation_20261208/root-verification/fresh/comparison.json) · [逐例评分](competition/aios-multiagent/validation_20261208/root-verification/fresh/verified-score.json)

### 麒麟现场串并行对照

四槽下测试了 **2 种故障组合，共 3 对串并行实验**。每对固定输入和评分规则，先并行、后串行。两侧各执行 4 项只读取证和 4 次模型调用（1 次初判、3 次复核），均通过双根因核验和三组复核。**其中 2 对工作流节时超过 20%。**

![麒麟现场配对测试图，三对的串并行耗时与相对节时，标出 20% 赛题目标](competition/aios-multiagent/docs/readme/live-benchmark.png)

| 故障组合与取证策略 | 串行工作流 | 并行工作流 | 工作流节时 | 调用方墙钟节时 |
| --- | ---: | ---: | ---: | ---: |
| [缺失＋非目录](competition/aios-multiagent/validation_20261216/ollama-four-slot-accepted-pair.zip) | 22.20 秒 | 15.28 秒 | **31.18%** | 31.06% |
| [缺失＋权限拒绝，服务优先](competition/aios-multiagent/validation_20261216/ollama-four-slot-h17b51cb7b2-pair.zip) | 22.38 秒 | 21.37 秒 | **4.49%** | 4.43% |
| [缺失＋权限拒绝，默认并行](competition/aios-multiagent/validation_20261216/ollama-h17-parallel-collection-pair.zip) | 23.28 秒 | 14.12 秒 | **39.35%** | 39.21% |

**同一权限样本为什么差这么多？** 服务优先时，磁盘查询要等服务查询返回。恢复默认并行后，这两项取证重叠了 4.40 秒。单项查询耗时也有波动，每种配置只测了一对，尚无法据此判断长期平均收益。[分段计时与调度分析](competition/aios-multiagent/validation_20261216/REPORT.md)

工作流计时覆盖取证、推理、复核与报告生成。调用方墙钟计时从发起调用到收到结果。两列分别按原始秒数计算 `1 − 并行耗时 ÷ 串行耗时`。点击表中故障组合下载回执，核对 `pairs/protocol.json`、`pairs/summary.json` 和串并行两份逐次记录。[归档校验值](competition/aios-multiagent/validation_20261216/checksums.json)

**历史六对单独统计。** 12 月 8 日的[正式现场复测](competition/aios-multiagent/validation_20261208/REPORT.md#六对正式现场复测)有 5/6 对有效，工作流节时中位数约 **3.6%**。另一对因服务取证超时未完成复核，保留失败记录。

## 工程验证与实验记录

### 本地轻量验证

| 检查 | 本地结果 |
| --- | --- |
| 代码检查 | Python 编译检查、Shell 脚本语法检查、工作台 JavaScript 语法检查通过 |
| 轻量测试 | 9/9 项通过，覆盖场景评分、失败计入分母、配对统计和回执合并 |
| 证据引用 | 当轮核对 72 处本地路径与标题引用、34 份证据校验值 |

首页的 9/9 徽章只记录本地轻量测试。本仓库已配置 GitHub Actions 离线复验工作流 [`.github/workflows/offline-verify.yml`](.github/workflows/offline-verify.yml)，在 `main` 分支推送或 PR 时自动运行 `verify_offline.py`；历史赛题 GitLab 仓库曾记录 [验证分支流水线 #18899](https://gitlab.eduxiji.net/T2026500849912657/project3328599-415726/-/pipelines/18899) 运行失败。

上表是接入准备阶段在本机执行的验证记录。检查重用已归档证据，模型调用为零。[本地验证口径与记录](competition/aios-multiagent/EVIDENCE_INDEX.md#本地轻量验证)

### 正确率、回归与复现

| 验证 | 结果及适用范围 |
| --- | --- |
| T3 现场故障注入 | 11 月 7 日 **9/10** 次工作流通过。保留一例服务角色输出校验失败的原始回执。 [逐例记录](competition/aios-multiagent/validation_20261107/T3_host_injection/202611070003/scores/summary.json) |
| T4 角色权限隔离 | **2/2** 次跨角色取证返回 HTTP 403，拒绝请求未进入后端取证。 [权限回执](competition/aios-multiagent/validation_20261125/phase2_live_integration/t4_single_role_scope_current_bb71be554c77/t4/t4_access_control.json) |
| 工作台后置证据校验 | 12 月 15 日麒麟现场三类验收 **3/3**，覆盖独立双根因、健康目标和证据不足。 [现场验收](competition/aios-multiagent/validation_20261215/live-smoke/contest-smoke-summary.json) |
| 历史工程回归 | 12 月 9 日批次记录 Maven 验证、**54 项 Python 测试**、工作台脚本检查和麒麟三类现场冒烟。 [环境与回执](competition/aios-multiagent/validation_20261209/REPORT.md) |

### 实验台账与失败记录

![实验台账汇总，左侧显示有效现场配对节时，右侧按实验口径显示量化条目状态](competition/aios-multiagent/docs/readme/experiment-ledger.png)

[实验台账 CSV](competition/aios-multiagent/EXPERIMENT_LEDGER.csv)已经逐项核对 **97 个历史入口**，共保留 **112 条量化记录、64 条失败明细**。失败明细可以是量化记录的子集，报告索引只供追溯。不同实验分别保留原分母，同一输入的多次运行按执行次数记录。

- **固定场景回放**　11 月 25 日双根因压力场景的两个历史批次分别为 **0/10** 和 **10/10**。通过批次的配对缩时中位数为 **33.34%**。 [先前批次](competition/aios-multiagent/validation_20261125/phase2_live_integration/current_benchmark_10pair_8a6be16_retry/benchmark-summary.json) · [通过批次](competition/aios-multiagent/validation_20261125/phase2_live_integration/current_benchmark_10pair_reviewguard_candidate/benchmark-summary.json)
- **框架对照**　冻结观测的 6 个输入各重复 3 次。Consilium **4/18**，LangGraph 和 AutoGen 各 **6/18**。该对照使用同模型、同观测和直接推理调用，覆盖范围限于冻结输入下的诊断结论。 [实验协议](competition/aios-multiagent/validation_20261208/framework/protocol.json) · [逐例评分](competition/aios-multiagent/validation_20261208/framework/score.json)

后续实验继续追加到同一张表，并用 CSV 重新生成图表。 [字段、去重口径与图表生成](competition/aios-multiagent/EVIDENCE_INDEX.md#实验台账)

## 快速开始

### 一条命令离线复验

在完整仓库根目录使用 Python 3.10 或更高版本运行。只需标准库，无需模型、服务账号或网络。

```bash
python3 competition/aios-multiagent/scripts/verify_offline.py
```

Windows 建议使用短路径检出仓库。遇到 `Filename too long` 时，可用 `git -c core.longpaths=true clone https://github.com/ZK-Labs-Organization/Consilium.git`（赛题原始公开溯源库为 `https://gitlab.eduxiji.net/T2026500849912657/project3328599-415726.git`）。

Windows 可把 `python3` 换成 `python`。脚本会重跑 9 项轻量测试、检查本地链接与归档校验值，再从六份原始回执核对双根因和三组复核，分别按 `finished_at − started_at` 和 `workflow_wall_seconds` 复算工作流与调用方墙钟节时。预期看到 `OK`、`31.18%`、`4.49%` 和 `39.35%`，对应墙钟节时为 `31.06%`、`4.43%`、`39.21%`。全部通过后退出码为 0。耗时来自历史记录。需要重新调用模型时再运行下方固定案例。

### 固定案例复现

从仓库根目录在 Linux 或 WSL2 运行。准备 Python 3.10、Git、curl、iproute2 和可达的 Ollama `qwen2.5:7b` 端点。Windows 宿主运行模型时，将 `AIOS_OLLAMA_HOST_OVERRIDE` 设置为实际 WSL 网关及隔离端口。输出目录须尚未创建。[依赖与端口说明](competition/aios-multiagent/ENV_CHECKLIST.md)

~~~bash
export AIOS_REPRO_EVIDENCE_ROOT="$PWD/../consilium-replay-01"
bash competition/aios-multiagent/scripts/repro.sh --fixture
~~~

完成后查看输出目录的 `workflow/report.json`，核对四个角色、任务时间、三组问答，以及最终评分及连接的原始审计。

### 工作台与现场取证

按演示手册准备隔离 Linux 后端、普通测试账号和获准读取的日志路径。启动 AIOS Kernel 与工作台后打开 [本地 Consilium 工作台](http://127.0.0.1:8766/)。在工作台选择「Linux 自适应诊断」，或打开「历史记录」回放。现场重现的后端地址、证书、日志路径、真值清单和四槽门槛见复验协议。 [工作台启动](competition/aios-multiagent/DEMO_RUNBOOK.md#工作台进程未启动时) · [麒麟现场命令](competition/aios-multiagent/COMPETITION_EVALUATION.md#四真实双根因与串并行)

### 离线核对权限样本

只需下载[本例 ZIP](competition/aios-multiagent/validation_20261216/ollama-h17-parallel-collection-pair.zip)，无需启动模型或后端。对照 `pairs/pair-01-w1.json`（串行）和 `pairs/pair-01-w4.json`（并行），查看 `messages` 中的三组问答、`final.evidence_verification` 中的候选和 `final.evidence_chain` 中的两条证据链。工作台默认历史回放使用另一份归档。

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
