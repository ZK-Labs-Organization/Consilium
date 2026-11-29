# Consilium

**基于 AIOS 的 Linux 主机多智能体诊断系统**

Consilium 是面向 Linux 主机的只读诊断系统。现场入口按任务范围、证据冲突、风险及资源预算，在单模型单 Agent、单模型多 Agent、双模型单 Agent、双模型多 Agent 四种执行策略之间动态选择。策略变化、取证、复核和预算都可以从工作台审计记录回看。

[系统架构](#系统架构) · [运行与复现](#运行与复现) · [验证结果](#验证结果) · [仓库与资料](#仓库与资料)

## 系统架构

现场运行采用自适应调度。Consilium 根据取证范围分派角色，证据回流后可追加只读取证。获得第二模型许可还需要足够的推理预算和 GPU 资源，结果不足时保留人工复核。详细策略、预算、启动和 API 示例见[自适应调度说明](competition/aios-multiagent/integration/ADAPTIVE_SCHEDULER.md)。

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

### 一次诊断如何完成

1. **分派取证。** Python 协调器根据任务所需能力选择角色。在真实后端模式下，磁盘、日志、服务和策略四项取证没有前置依赖，可以并行启动。每个角色进程保存自己的消息、任务历史和调用记录。
2. **按依赖复核。** 三对角色分别发送问题和回复。协调器在相关证据就绪后提交复核任务。审计记录包含任务状态、时间和消息所引用的证据。
3. **汇总与导出。** 系统校验模型输出并把结论关联到原始证据。工作台可查看原始工具结果、复核消息、模型校验和失败记录，并导出完整审计 JSON。

### AIOS 与业务协调的分工

Consilium 的 Python 协调器管理业务任务图、角色分派和任务之间的依赖。角色进程通过 Cerebrum 构造模型和工具查询，提交到 AIOS 的 `/agents/submit`。项目适配的 Agent Factory 进程池接收四类允许的工作项，短生命周期查询 Agent 再经 AIOS Kernel 调度 LLM 和工具调用。内核按角色检查工具权限和请求范围，实际取证由只读适配器访问 Linux ThreshCore 后端。[AIOS 接入机制及进程证据](competition/aios-multiagent/integration/AIOS_NATIVE_AGENT_FACTORY.md)

该工作流的业务操作限定为只读取证和诊断。在固定场景中，系统可展示处置提案和审批条件。校验证据源和账号时会产生正常的后台登录审计。ThreshCore 为本仓库的 Linux 取证后端，Consilium 工作台是当前可运行的交互入口。

## 运行与复现

### 准备环境

| 组件 | 本次复验环境及准备方式 |
| --- | --- |
| Linux | Ubuntu 22.04 WSL2 x86_64 |
| AIOS 与 Cerebrum | 按环境清单部署源码和 Python 虚拟环境，复验使用 Python 3.10.12 |
| 本地模型 | Ollama 提供 `qwen2.5:7b`，本次复验为 Ollama 0.40.16。WSL 访问宿主机隔离端口 `11435` |
| 取证后端 | 运行独立的 Linux ThreshCore 实例。为命令行复现准备一个已创建的普通测试账号（`role=0`），并配置可读日志和测试数据目录 |

先按[环境清单](competition/aios-multiagent/ENV_CHECKLIST.md)与[工作台手册](competition/aios-multiagent/DEMO_RUNBOOK.md)准备服务。环境清单中有历史机器参数，本次复验的实际环境与模型身份以[证据索引](competition/aios-multiagent/validation_20261128/candidate-f0cb36c/evidence-index.json)为准。

### 命令行运行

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

- **Linux 现场取证**从本地隔离后端取证。选择「开始运行」后可以逐步查看任务分派、三组双向复核和模型输出校验。当前主机健康时，诊断可能只给观察结论。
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
| 四类可协作 Agent 和四个可并行子任务 | [实跑工作流 JSON](competition/aios-multiagent/validation_20261128/candidate-f0cb36c/live/workflow/live-workflow-20261128-154147-6fe7bf.json)中的角色进程、任务分派与时间记录 |
| 三组跨角色双向交互，遵守前置任务依赖 | 同一工作流的 `messages`、`states` 与 `events` |
| 并发耗时下降不少于 20%，并正确完成任务 | [同版本复验报告](competition/aios-multiagent/validation_20261128/candidate-f0cb36c/REPORT.md)与各场景的串并行配对原始记录 |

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
