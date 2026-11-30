# Consilium

**基于 AIOS 的 Linux 主机多智能体诊断系统**

Consilium 是面向 Linux 主机的只读诊断系统。现场入口按任务范围、证据冲突、风险及资源预算，在单模型单 Agent、单模型多 Agent、双模型单 Agent、双模型多 Agent 四种执行策略之间动态选择。策略变化、取证、复核和预算都可以从工作台审计记录回看。

[系统架构](#系统架构) · [运行与复现](#运行与复现) · [验证结果](#验证结果) · [仓库与资料](#仓库与资料)

## 系统架构

### 现场自适应调度

| 策略 | 执行方式 | 典型触发条件 |
| --- | --- | --- |
| L1 | Qwen2.5 7B 与单 Agent | 单一证据域的低风险查询 |
| L2 | Qwen2.5 7B 与多个专员 Agent | 任务需要跨域取证，按能力分派可并行的工作 |
| L3 | Qwen2.5 7B、Llama 3.1 8B 与单 Agent | 单一证据域出现冲突、证据不足或风险需要复核 |
| L4 | 两个模型与多个专员 Agent | 跨域取证同时需要独立模型复核 |

Consilium 的 Python 协调器根据任务范围选择起点，结合已观测的证据、风险和资源重新判断。初判和复核都可申请追加只读取证，协调器按工具权限和剩余预算分派。第二个模型受驻留状态、显存和推理预算约束；条件不足时保留当前可执行策略及人工复核状态。AIOS 与 Cerebrum 提供 Agent Factory、模型和工具调用及角色权限检查，证据来自 Linux ThreshCore 后端。[调度逻辑、资源门槛与 API](competition/aios-multiagent/integration/ADAPTIVE_SCHEDULER.md)

### 固定验收流程

以下流程用于固定场景和历史可复现验收。

```mermaid
flowchart LR
    A[主机事件或固定场景] --> B[Consilium Python 协调器]
    B --> C[磁盘 日志 服务 安全四个角色进程]
    C --> D[三组双向复核]
    D --> E[诊断报告与审计]
    C --> F[AIOS Agent Factory 接口]
    F --> G[项目适配的进程池]
    G --> H[AIOS Kernel]
    H --> I[Ollama 本地 7B 模型]
    H --> J[只读适配器]
    J --> K[Linux ThreshCore 后端]
```

| 角色 | 负责的证据 | 参与复核 |
| --- | --- | --- |
| DiskAgent | 磁盘容量、挂载点及压力信号 | 与 LogAgent 核对日志是否发生在相关文件系统和时间窗 |
| LogAgent | 日志事件、错误码、时间窗口和路径 | 与 DiskAgent、ServiceAgent 核对错误与主机状态的对应关系 |
| ServiceAgent | systemd 单元状态、服务失败信息及相关配置证据 | 与 LogAgent 确认服务错误，与 SafetyAgent 核对诊断的处置边界 |
| SafetyAgent | 工具权限、证据范围与审批状态 | 与 ServiceAgent 复核建议所需的权限和审批 |

### 固定验收如何完成

1. **分派取证。** Python 协调器根据任务所需能力选择角色。固定验收的真实后端流程中，磁盘、日志、服务和策略四项取证没有前置依赖，可以并行启动。每个角色进程保存自己的消息、任务历史和调用记录。
2. **按依赖复核。** 三对角色分别发送问题和回复。协调器在相关证据就绪后提交复核任务。审计记录包含任务状态、时间和消息所引用的证据。
3. **汇总与导出。** 系统校验模型输出并把结论关联到原始证据。工作台可查看原始工具结果、复核消息、模型校验和失败记录，并导出完整审计 JSON。

### AIOS 与业务协调的分工

Consilium 的 Python 协调器管理业务任务图、角色分派和任务之间的依赖。角色进程通过 Cerebrum 构造模型和工具查询，提交到 AIOS 的 `/agents/submit`。项目适配的 Agent Factory 进程池接收主诊断和四类专员的授权工作项，短生命周期查询 Agent 再经 AIOS Kernel 调度 LLM 和工具调用。内核按角色检查工具权限和请求范围，实际取证由只读适配器访问 Linux ThreshCore 后端。[AIOS 接入机制及进程证据](competition/aios-multiagent/integration/AIOS_NATIVE_AGENT_FACTORY.md)

该工作流的业务操作限定为只读取证和诊断。在固定场景中，系统可展示处置提案和审批条件。校验证据源和账号时会产生正常的后台登录审计。ThreshCore 为本仓库的 Linux 取证后端，Consilium 工作台是当前可运行的交互入口。

## 运行与复现

### 准备环境

| 组件 | 本次复验环境及准备方式 |
| --- | --- |
| Linux | Ubuntu 22.04 WSL2 x86_64 |
| AIOS 与 Cerebrum | 按环境清单部署源码和 Python 虚拟环境，复验使用 Python 3.10.12 |
| 本地模型 | Ollama 提供 `qwen2.5:7b`，双模型策略另需 `llama3.1:8b`。历史固定流程使用隔离端口 `11435`，双模型验收使用 `11436` |
| 取证后端 | 运行独立的 Linux ThreshCore 实例。为命令行复现准备一个已创建的普通测试账号（`role=0`），并配置可读日志和测试数据目录 |

先按[环境清单](competition/aios-multiagent/ENV_CHECKLIST.md)与[工作台手册](competition/aios-multiagent/DEMO_RUNBOOK.md)准备服务。环境清单中有历史机器参数，本次复验的实际环境与模型身份以[证据索引](competition/aios-multiagent/validation_20261128/candidate-f0cb36c/evidence-index.json)为准。

### 固定流程命令行复现

在 WSL 中进入仓库根目录。以下命令假设 Ollama 在 WSL 宿主机的隔离端口监听。将后端地址、日志位置和数据目录通过 `THRESHCORE_INTEGRATION_BASE`、`THRESHCORE_LOG_PATH` 和 `THRESHCORE_FIXTURE_ROOT` 设置为自己的隔离环境。运行阶段从本地环境读取 `THRESHCORE_INTEGRATION_USERNAME` 和 `THRESHCORE_INTEGRATION_PASSWORD`。

```bash
project=competition/aios-multiagent
gateway=$(ip route show default | awk 'NR==1 {print $3}')
export AIOS_OLLAMA_HOST_OVERRIDE="http://${gateway}:11435"
bash "$project/scripts/repro.sh" --preflight
bash "$project/scripts/repro.sh" run
```

预检核对依赖、模型端点、后端健康和日志路径。依赖缺失时脚本可初始化固定版本的 AIOS、Cerebrum 与 Python 环境。正式运行会启动独立的只读 Kernel，使用已配置的测试账号执行诊断，退出时关闭本次启动的 Kernel。结果路径以命令输出为准。

### 网页工作台

按[工作台启动步骤](competition/aios-multiagent/DEMO_RUNBOOK.md#工作台进程未启动时)启动 Kernel 与工作台，在浏览器打开 `http://127.0.0.1:8766/`。

- **Linux 自适应诊断**连接隔离后端，支持「服务巡检」和「跨域取证」两个起点。工作台展示实际执行策略、切换原因、协作回执、调用预算和报告。双模型策略需要在 Kernel 启用 `llama3.1:8b` 并指向隔离 Ollama 的 `11436` 端口。[双模型配置及 CLI 示例](competition/aios-multiagent/integration/ADAPTIVE_SCHEDULER.md#启用双模型)
- **进阶双根因演练**使用固定证据，展示磁盘压力和配置权限两个独立分支，以及各自的处置提案。演示结束后可导出本轮完整审计。
- **历史记录**可回看已归档的工作流。工作台内历史实验和本 README 引用的同版本复验分别对应各自的运行编号与版本。

### 串并行基准

下面的脚本对固定证据回放执行一 worker 串行与四 worker 并发配对，使用独立 Kernel。运行前准备 AIOS Python 环境和隔离模型端点，确保 `8005` 空闲，并使用尚不存在的输出目录。若 WSL 无法读取 Windows 工作树的提交，可在 PowerShell 取完整哈希作为第二个参数。

```bash
commit=$(git rev-parse HEAD)
out="$HOME/consilium-benchmark-$(date +%Y%m%d-%H%M%S)"
bash competition/aios-multiagent/validation_20261127/disk_log_review_followup/run.sh "$out" "$commit"
```

每个场景保存 `benchmark-summary.json` 和逐轮结果。串行与并发使用同一份输入和评分器，交替安排先后顺序，预热不计入统计。耗时降幅按每组 `(串行耗时 − 并发耗时) / 串行耗时` 计算，再取场景内的中位数。完整环境复验及公开集入口见[运行说明](competition/aios-multiagent/README.md#运行)。

## 验证结果

### 根因证据呈现与逐项复核

在 24 例新采集的麒麟留出上，原动态、结构化动态、结构化加逐项复核、强单 Agent 严格通过分别为 **11/24、11/24、12/24、10/24**。可诊断故障分别为 **6/18、6/18、7/18、9/18**。八个路径与只读挂载双根因中，逐项复核从 **0/8** 提高到 **2/8**，与强单 Agent 相同。三个病例中两个局部复核已给出正确对象，最终合并却把报错文件重新写成根因。逐项复核耗费 **55 次模型调用**，原动态为 **24 次**。本轮使用同一 Qwen2.5 7B，属于麒麟实采证据回放实验。参赛工作台沿用已验收的默认策略。 [对照设计、逐例评分与原始响应](competition/aios-multiagent/validation_20261129/adaptive/conclusion/REVIEW_REPORT.md)

### 冻结候选版与麒麟现场验收

2026 年 11 月 30 日，候选代码 `cf13469` 通过麒麟 HTTP 工作台 **3/3**。父路径故障定位到实际阻断对象并引用本次运行的证据；健康目标旁有失败单元时无误归因；证据不足时保留人工复核。父路径确诊由可核验的路径观测校验补全，审计单独标明来源。

同一候选版的串并行现场复验 **6/6** 完成，完整工作流逐对耗时降幅中位 **26.75%**，任务图 **27.25%**。六次并行均在首个结果返回前分派四个根任务，轨迹可查四角色自动分派、三组跨角色问答及前置依赖。20 例麒麟实采留出中，动态调度和强单 Agent 均严格通过 **9/20**，故障严格通过分别为 **5/14** 和 **7/14**，健康误报分别为 **0/4** 和 **2/4**。动态组的四例跨域双根因均未准确确诊。 [候选版报告、原始记录与复现协议](competition/aios-multiagent/validation_20261129/adaptive/conclusion/RELEASE_REPORT.md)

### 自适应入口功能验收

| 验证 | 最新结果 |
| --- | --- |
| 真实后端与工作台 | WSL2 和银河麒麟 V11 LoongArch64 后端各通过 L1、L2、L1 → L3、L2 → L4，共 8 条现场路径 |
| 双模型链路 | L3、L4 通过 AIOS 完成 Qwen 初判、Llama 复核、Qwen 定稿，审计记录显示写授权为 false |
| 自动化与构建 | Java 1,283 项（1,277 通过、6 跳过、零失败），Python 37 项与前端 9 项全部通过，前端生产构建通过 |

麒麟链路中，Java 和数据库运行于 QEMU 麒麟来宾，AIOS 运行于 WSL2，两个模型运行于 Windows。当前入口的验收覆盖功能、权限、预算与调用；以下历史测试分别对应各自的版本及任务范围。[最新验收报告与八条审计](competition/aios-multiagent/validation_20261129/adaptive/REPORT.md)

### 根因路径与证据引用修复

遇到目录路径类失败时，先取路径组件证据，再判断致因对象。报告分别记录失败操作路径、致因对象和实际证据引用。16 例独立留出配对中，修复前后总体严格通过 **8/16 → 10/16**，可诊断故障 **4/10 → 5/10**，错误标为「证据支持」**5 例 → 0 例**。新版答对且模型原答引用完整 **3/10**，答对且最终验证证据链完整 **5/10**。端到端配对中位降幅 **25.76%**，计时覆盖 AIOS 和实采证据回放。旧 24 例回归另报 **9/24 → 14/24**。[独立留出、回归与麒麟现场边界](competition/aios-multiagent/validation_20261129/adaptive/conclusion/PATH_REPORT.md)

### 诊断结论与 40 例留出

诊断报告、CLI 和工作台分开显示**工具观测到的目标状态、原因判断、带证据引用的候选及人工复核要求**。服务已失败时可以如实报告失败，同时保留原因待查。[诊断字段](competition/aios-multiagent/integration/ADAPTIVE_SCHEDULER.md#读取诊断结论)

2026 年 11 月 30 日，以 40 个新采集的麒麟来宾 systemd 场景执行 120 次真实 AIOS 运行。动态调度、强单 Agent、固定 L4 分别严格通过 **25/40、17/40、18/40**，可诊断故障分别为 **9/24、6/24、7/24**。健康误报分别为 **0/10、5/10、5/10**，三组在 6 个证据不足场景均合理拒判。动态组端到端中位 **5.39 秒**，强单 Agent **3.40 秒**，固定 L4 **10.59 秒**。动态组工具调用少 **55%**，故障完整引用仍为 **0/24**。主对照计时包含 AIOS 调度和实采证据回放，实采及跨机工具网络耗时另计。[协议、分层结果、错例和审计](competition/aios-multiagent/validation_20261129/adaptive/conclusion/REPORT.md)

同一批 8 个双根因的匹配对照中，固定 L1、L2 和 L4 各为 **0/8**。另经麒麟真实后端和工作台核验运行、失败两条服务状态，审计均显示只读。

### 16 例三组留出对照

在同一批 16 个新采集的麒麟来宾 systemd 场景中，三组共完成 48 次计分运行，使用同一证据回放、模型摘要、预算与评分器。严格正确分别为动态调度 **4/16**、强单 Agent **3/16**、固定 L4 **3/16**。故障严格正确分别为 **0/12、1/12、0/12**，健康误报分别为 **0/4、0/4、1/4**。动态组候选根因字段与故障真值一致 **12/12**，同时全部标为未解决，故障确诊按原口径记 **0/12**。

动态组使用 **34** 次工具调用和 **50** 次模型调用，对应强单 Agent 的 **71/49** 次和固定 L4 的 **70/54** 次。三组端到端中位耗时为 **11.75、12.06、12.26 秒**，动态组相对两组的配对中位降幅为 **10.62%** 和 **19.40%**，收益主要集中在健康样本。计时覆盖真实 AIOS 和本地推理、使用麒麟实采证据回放，现场采集耗时另计。[完整协议、分层结果和原始记录](competition/aios-multiagent/validation_20261129/adaptive/contrast/REPORT.md)

### 固定流程与诊断实验

2026 年 11 月 28 日的同版本复验绑定受测提交 `f0cb36c`、Ubuntu 22.04 WSL2、相同的 `qwen2.5:7b` 模型摘要和 AIOS 源码快照。公开集使用独立评测器。结果与原始文件的 SHA-256 可从[复验报告](competition/aios-multiagent/validation_20261128/candidate-f0cb36c/REPORT.md)和[证据索引](competition/aios-multiagent/validation_20261128/candidate-f0cb36c/evidence-index.json)核对。

| 验证 | 结果与范围 |
| --- | --- |
| 固定场景完整流程通过 | 7 个场景、30 组配对。串行和四路并发完整通过各 **30/30**，最终根因标签正确各 **30/30**。 |
| 固定场景性能 | 各场景配对中位耗时降幅为 **24.14%–43.68%**。双根因场景完成 10 组配对，串行中位 30.91 秒、并发中位 19.48 秒，配对中位耗时降幅 **36.84%**。 |
| 权限场景重复验证 | 一个已在历史复验中使用的权限场景重复 5 组，串行和并发各 **5/5** 通过。 |
| 真实 Linux 后端 | 四个独立角色进程完成四项只读取证、三组双向复核和七次通过校验的模型输出，可核对 Factory execution ID 和处理进程。 |
| 银河麒麟现场性能 | 同一代码、模型、后端和评测器，六组串并行配对均通过，完整工作流耗时的配对降幅中位 **23.27%**，任务图配对降幅中位 **23.94%**。每轮重新从麒麟后端取证。[运行环境、配置与原始记录](competition/aios-multiagent/validation_20261129/kylin-live/FOLLOWUP.md#麒麟现场性能) |
| 单模型独立根因定位 | 不提供检索排名、规则结论或重试提示，单次回答，从全部已提供的候选提交中找根因。四例精确命中 **2/4**。[方法与原始记录](competition/aios-multiagent/validation_20261129/model-only-rca/REPORT.md) |
| RootCauseBench | 四个公开样本全部完成，完整多 Agent 流程根因提交命中 **1/4**，首故障服务命中 **3/4**。事后复算只取检索首项，提交命中 **3/4**。 |

固定场景由代码计算部分因果检查，约束模型复核选项，并按规则汇总最终根因。模型负责角色报告、受约束复核和解释。因此，30/30 衡量的是固定证据下的完整流程。真实后端验证取证、协作和报告校验，模型报告保留根因未确认；提交级定位单看公开集。三组复核按各自证据依赖就绪后调度，汇总等待各组完成。另已在 QEMU LoongArch64 的银河麒麟 V11 完成真实后端验收，AIOS 仍运行于 WSL2，本地模型运行于 Windows。[麒麟验证记录](competition/aios-multiagent/validation_20261129/kylin-live/REPORT.md)[验证口径与计算记录](competition/aios-multiagent/validation_20261129/metric-audit/README.md)

11 月 29 日另有 12 个预先冻结的合成留出场景，限定于同一套规则和标签，完整流程通过 **12/12**。四例代表场景的综合判断对照得分为单角色 **1/4**、四角色独立 **1/4**、四角色加复核 **2/4**。[留出复验及对照](competition/aios-multiagent/validation_20261129/run-cafdb77-01/REPORT.md)

麒麟新增十例来宾受控观测。同证据独立根因对照中，单模型严格命中 **3/8**，四角色独立 **1/8**，四角色加复核 **0/8**，相同调用次数的通才对照 **1/8**。单模型在两个健康场景均无误报。样本含证据冲突、双根因与磁盘写满。[协议、原始答案及错例](competition/aios-multiagent/validation_20261129/kylin-live/FOLLOWUP.md#同证据任务对照与独立根因)

另有一轮论文式主动取证对照，冻结了 40 个麒麟来宾观测。相同调用次数下，单 Agent 的状态与完整根因正确 **18/32**，四角色加复核 **8/32**。[实验协议、评分、预算限制和原始记录](competition/aios-multiagent/validation_20261129/kylin-live/PAPER_RESULTS.md)

WSL2 的可复现实验与麒麟后端的真实取证共同覆盖两类验收。按环境、受测版本与评测口径查看[跨环境验证证据](competition/aios-multiagent/validation_20261129/CROSS_ENVIRONMENT.md)。

### 赛题对应

Consilium 参与 2026 年全国大学生计算机系统能力大赛操作系统设计赛，中西部与华南区域赛功能挑战赛道，赛题为「智能体操作系统中的多智能体协作技术」。团队为**走到哪算哪**，来自陕西机电职业技术学院，成员为赵文凯、张恩予、刘孜璇。

| 赛题要求 | 复核入口 |
| --- | --- |
| 四类可协作 Agent 和四个可并行子任务 | [冻结版麒麟协作审计](competition/aios-multiagent/validation_20261129/adaptive/conclusion/release-timing-02/collaboration-audit.json)与[原始运行轨迹](competition/aios-multiagent/validation_20261129/adaptive/conclusion/release-timing-02/runs.zip) |
| 三组跨角色双向交互，遵守前置任务依赖 | 同一批现场轨迹中的 `messages`、`states` 与 `events` |
| 并发耗时下降不少于 20%，并正确完成任务 | [现场配对汇总](competition/aios-multiagent/validation_20261129/adaptive/conclusion/release-timing-02/pairs/summary.json)、[工作台三例](competition/aios-multiagent/validation_20261129/adaptive/conclusion/release-live-04/contest-smoke-summary.json)与[开放留出逐例评分](competition/aios-multiagent/validation_20261129/adaptive/conclusion/release-final-results/comparison/score.json) |

## 仓库与资料

| 路径 | 内容 |
| --- | --- |
| [`competition/aios-multiagent/integration/`](competition/aios-multiagent/integration/) | 角色进程、任务图、AIOS Kernel 与 Agent Factory 适配、工作台后端 |
| [`competition/aios-multiagent/adapter/`](competition/aios-multiagent/adapter/) | ThreshCore 只读取证客户端 |
| [`competition/aios-multiagent/web/`](competition/aios-multiagent/web/) | 诊断工作台页面 |
| [`competition/aios-multiagent/fixtures_v2/`](competition/aios-multiagent/fixtures_v2/) 与 [`tools/`](competition/aios-multiagent/tools/) | 固定场景、回放、评分和基准工具 |
| [`competition/aios-multiagent/public_data/`](competition/aios-multiagent/public_data/) | 固定的公开数据子集、来源与许可 |
| [`src/`](src/) | Java 取证后端源码与测试 |

- [技术说明与历史实验索引](competition/aios-multiagent/README_technical_2026-11-27.md)
- [固定证据下的单角色与团队对照](competition/aios-multiagent/validation_20261127/same_evidence_comparison/REPORT.md)
- [隔离 Linux 后端的 ENOSPC 故障注入记录](competition/aios-multiagent/validation_20261125/phase2_live_integration/答辩演示证据记录_2026-11-25.md)
- [公开集来源、评测方式和范围](competition/aios-multiagent/PUBLIC_DATASETS.md)

## 许可与贡献

源代码采用 [Apache-2.0](LICENSE)，文档采用 [CC BY-SA 4.0](LICENSE-docs.md)。第三方组件和再分发说明见 [NOTICE](NOTICE)。提交问题或改动时可参考[贡献说明](CONTRIBUTING.md)。
