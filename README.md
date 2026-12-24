# Consilium · 基于 AIOS 的 Linux 多智能体诊断工作台

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-2563eb?style=flat-square)](LICENSE)
[![Docs: CC BY-SA 4.0](https://img.shields.io/badge/Docs-CC_BY--SA_4.0-435563?style=flat-square)](LICENSE-docs.md)
[![Linux validation: Kylin V11](https://img.shields.io/badge/Linux_validation-Kylin_V11-127a6b?style=flat-square)](competition/aios-multiagent/validation_20261216/REPORT.md)
[![Test evidence: archived](https://img.shields.io/badge/Test_evidence-archived-127a6b?style=flat-square)](competition/aios-multiagent/EVIDENCE_INDEX.md)
[![GitLab CI main](https://gitlab.eduxiji.net/T2026500849912657/project3328599-415726/badges/main/pipeline.svg)](https://gitlab.eduxiji.net/T2026500849912657/project3328599-415726/-/pipelines?ref=main)
[![本地轻量测试 9/9](https://img.shields.io/badge/local_tests-9%2F9-127a6b?style=flat-square)](#本地轻量验证)

一次服务启动同时报出“文件不存在”和“权限不足”。运维人员需要知道，究竟缺了哪个目录，服务进程又在哪一级目录被拒绝。

Consilium 让磁盘、日志、服务和安全四个 Agent 并行取证，交叉复核模型的判断。工作台把每条根因关联到**本次启动的失败操作、错误码和实际阻断位置**。证据不足时交给人工复核，全程只读。

**项目来源与本届贡献**　团队沿用前期 ThreshCore 的 Java 取证后端，旧运维界面已移除。本届开发的 Consilium 工作台负责四角色协作、按证据依赖调度、双根因校验和配对评测。[贡献边界、开发过程与 AI 使用说明](docs/process/CONTRIBUTIONS.md) · [源码来源](NOTICE)

[初赛技术文档（Word）](competition/aios-multiagent/docs/preliminary/陕西机电职业技术学院初赛技术文档.docx) · [作品进展汇报（PPT）](competition/aios-multiagent/docs/preliminary/陕西机电职业技术学院-作品进展汇报.pptx)

[权限双根因](#一次启动失败两个独立根因) · [系统架构](#系统架构) · [实验结果](#测试与实测) · [快速开始](#快速开始)

[启动工作台](competition/aios-multiagent/DEMO_RUNBOOK.md#工作台进程未启动时) · [答辩演示](competition/aios-multiagent/DEMO_RUNBOOK.md#2-工作台演示顺序) · [赛题证据索引](competition/aios-multiagent/EVIDENCE_INDEX.md) · [复验协议](competition/aios-multiagent/COMPETITION_EVALUATION.md)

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

## 测试与实测

### 后置校验能改善诊断吗

在 **16 个独立冻结样本**上，复用同一批模型输出，按同一份独立真值评分。全部样本与双根因组的严格通过数都增加了 6 例。

| 严格通过数 | 校验前 | 校验后 |
| --- | ---: | ---: |
| 全部样本 | 7/16 | **13/16** |
| 其中双根因 | 0/8 | **6/8** |
| 其中健康目标 | 4/4 | **4/4** |
| 其中证据不足 | 2/2 | **2/2** |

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

## 快速开始

### 一条命令离线复验

在完整仓库根目录使用 Python 3.10 或更高版本运行。只需标准库，无需模型、服务账号或网络。

```bash
python3 competition/aios-multiagent/scripts/verify_offline.py
```

Windows 建议使用短路径检出仓库。遇到 `Filename too long` 时，可用 `git -c core.longpaths=true clone https://gitlab.eduxiji.net/T2026500849912657/project3328599-415726.git`。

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

## 工程验证与实验记录

### 本地轻量验证

| 检查 | 本地结果 |
| --- | --- |
| 代码检查 | Python 编译检查、Shell 脚本语法检查、工作台 JavaScript 语法检查通过 |
| 轻量测试 | 9/9 项通过，覆盖场景评分、失败计入分母、配对统计和回执合并 |
| 证据引用 | 当轮核对 72 处本地路径与标题引用、34 份证据校验值 |

首页的 GitLab 徽章读取 `main` 实时状态，当前为 `unknown`，主分支没有配置流水线。[验证分支流水线 #18899](https://gitlab.eduxiji.net/T2026500849912657/project3328599-415726/-/pipelines/18899) 运行失败。绿色的本地测试徽章记录 9 项轻量测试结果，范围不含模型准确率或现场部署。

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
