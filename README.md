# Consilium

**基于 AIOS 的 Linux 主机只读诊断系统**

Consilium 面向 Linux 服务故障与跨域运维排查。它按任务范围、证据冲突、风险和预算选择单 Agent 或多 Agent，按需调用第二个本地模型。工作台提供目标状态、候选根因、证据引用和运行审计。赛题验收在同一系统中使用固定四角色任务图，验证并行取证、双向复核与任务依赖。

工作台在模型汇总之后执行确定性的后置证据校验，校验通过才发布证据支持的候选根因。报告及审计导出保留模型候选、实际阻断对象、失败操作、证据引用、拒绝原因和校验输入摘要。校验复用本次只读取证，不额外调用模型，也不从观测中补造模型没有提出的根因。现场路径校验使用后端安全遍历后返回的策略范围内连续元数据；权限错误使用调用级实际执行身份和从根开始的连续路径元数据，缺少任一项时保持待查。现场 EROFS 仍待接入只读挂载观测。 [本轮实现、对手借鉴与验收](competition/aios-multiagent/validation_20261215/REPORT.md)：44 项集成检查、3 项校验原语检查、16 份封存预测一致性回放、麒麟工作台三类冒烟和浏览器展示检查通过。

现场集成的只读 HTTP 查询默认时限为 40 秒，可用 `THRESHCORE_TIMEOUT_SECONDS` 在 1–120 秒内覆盖。低风险、无证据冲突、完整双路径故障且预算足够时，默认同批调度初判与三组独立复核；`AIOS_OVERLAP_INITIAL_REVIEW=0` 可关闭。已请求的任一初始观测缺失时停止推理，保留其他已取得证据和预算限制并要求复核。Linux 固定 `df -h` 观测使用独立的 20 秒进程时限，超时不会自动重放命令。模型队列默认保留分组 FIFO。隔离的无状态模型路由可以显式使用 `AIOS_INTEGRATION_LLM_WORKERS=4`；再设置 `AIOS_PIPELINE_TARGET_REVIEW=1` 可试用按证据依赖提前发起复核的调度。新采集器的一对现场验证中，串行和并行均通过严格评分，耗时从 26.56 秒降到 23.04 秒。完整结果与限制见[取证修复与并行验证](competition/aios-multiagent/validation_20261216/REPORT.md)。

配置 `THRESHCORE_SERVICE_EVIDENCE_DIR` 后，Linux 服务巡检通过一次固定 `systemctl show` 查询同时读取状态和 InvocationID，再读取对应调用的 stderr；不再单独发起 5 秒的身份查询。未配置该采集目录时仍使用原有 `systemctl status` 入口。查询失败、单元不匹配或必要属性缺失时拒绝发布有效状态。

隔离麒麟环境可用 `AIOS_PRIORITIZE_SERVICE_OBSERVATION=1` 试用目标服务优先取证。日志与策略继续并行，服务查询返回后再发起磁盘查询。结果和适用范围见[服务优先取证验证](competition/aios-multiagent/validation_20261216/REPORT.md#12-月-17-日服务优先取证)。 服务取证支持独立分段验证，见[服务取证分段复测](competition/aios-multiagent/validation_20261216/REPORT.md#12-月-17-日服务取证分段复测)。 隔离麒麟首查可提前准备专用账号的用户管理器，步骤与耗时见[服务首查会话冷启动记录](competition/aios-multiagent/validation_20261216/REPORT.md#服务首查的-pam-会话冷启动)。 模型初判与复核使用紧凑提示，调用级路径观测及权限字段保留；同目标最小配对结果见[模型初判与复核减负](competition/aios-multiagent/validation_20261216/REPORT.md#12-月-17-日模型初判与复核减负)。

带评分基准的现场计时会先做一次不计时的只读服务查询，确认目标故障仍符合双根因样本；样本漂移时在模型调用前退出。隔离推理端已验证三组复核可占用独立槽，本次配对因样本漂移未通过严格计分。[槽位诊断和现场校验](competition/aios-multiagent/validation_20261216/REPORT.md#推理槽位定位与计时前现场校验)

恢复现场样本后，显式指定隔离后端准许的 `THRESHCORE_LOG_PATH`，并在计时前核对日志与双根因取证。四槽严格配对两侧均通过双根因和三组复核，每侧四次取证、四次模型调用，工作流耗时从 22.20 秒降到 15.28 秒，单对缩时 31.18%。[本次验收及复现记录](competition/aios-multiagent/validation_20261216/REPORT.md#日志路径校正后的四槽严格配对)

隔离采集器可在受信的调用级 stderr 目录中为同一单元及 InvocationID 写入 `.euser` 旁证，内容为测得的非 root 生效用户名。后端在原服务查询中读取旁证，为获准的权限错误路径附上连续元数据。计时前预检和现场结论共用严格路径校验。独立的缺失与权限拒绝样本完成四槽严格配对，两侧均通过双根因和三组复核，单对缩时 4.49%。[独立样本验收](competition/aios-multiagent/validation_20261216/REPORT.md#独立权限双根因的现场取证)

**评审入口** · [Consilium 诊断工作台](competition/aios-multiagent/web/) · [现场启动与演示](competition/aios-multiagent/DEMO_RUNBOOK.md)

浏览器打开 `http://127.0.0.1:8766/` 后，可查看四角色任务图、并行取证、智能体问答和运行审计。工作台由 Consilium 的 Python 服务提供。真实 Linux 场景通过只读适配器调用 ThreshCore 取证 API。

[系统架构](#系统架构) · [运行与复现](#运行与复现) · [验证结果](#验证结果) · [赛题对应](#赛题对应) · [仓库与资料](#仓库与资料)

评审源码与演示入口见默认分支。历史验收快照 `consilium-contest-20261130` 已完成麒麟工作台三例、浏览器审计导出与四角色任务图彩排。正式性能和 30B 补充对照的取证版本均可追溯。 [冻结与提交彩排记录](competition/aios-multiagent/validation_20261129/submission-rehearsal/REPORT.md)

## 系统架构

### 现场自适应诊断

```mermaid
flowchart TB
    Request["工作台或 CLI · 目标服务、证据域、风险与预算"]
    Planner["Consilium 协调器 · L1–L4 策略选择、任务分派与依赖"]
    Agents["角色进程 · 主诊断 Agent ＋ 按需启动专员"]
    Factory["Cerebrum SDK → AIOS Agent Factory · 进程池适配"]
    Kernel["AIOS Kernel · 模型与工具队列、角色权限检查"]
    Models["本地 Ollama · Qwen2.5 7B，按需 Llama 3.1 8B"]
    Backend["只读适配器 → Linux ThreshCore 后端"]
    Result["工作台与审计 · 目标状态、候选根因、证据引用、人工复核"]

    Request --> Planner
    Planner --> Agents
    Agents --> Factory
    Factory --> Kernel
    Kernel --> Models
    Kernel --> Backend
    Kernel -.->|工作项回执与模型资源状态| Planner
    Planner -->|校验证据与结论| Result
```

| 策略 | Agent 与模型 | 典型触发条件 |
| --- | --- | --- |
| L1 | 主诊断 Agent · Qwen2.5 7B | 单一证据域、低风险 |
| L2 | 主诊断与按需专员 · Qwen2.5 7B | 跨域取证，按能力分派可并行子任务 |
| L3 | 主诊断 Agent · Qwen2.5 7B ＋ Llama 3.1 8B | 单域诊断需要第二模型复核 |
| L4 | 主诊断与按需专员 · Qwen2.5 7B ＋ Llama 3.1 8B | 跨域诊断同时需要第二模型复核 |

协调器根据入口请求选取 L1 或 L2。多 Agent 模式由磁盘、日志、服务或安全专员取证，主诊断 Agent 根据回执作答。初判可申请追加只读取证，新证据可改变任务范围。出现冲突、证据不足或风险需要复核时，协调器检查第二模型就绪状态和可用预算。满足条件时由 Qwen 初判、Llama 复核、Qwen 定稿，运行记录进入 L3 或 L4。复核条件不足或证据未支持结论时，报告保留相应限制及人工复核状态。 [策略、资源门槛和诊断字段](competition/aios-multiagent/integration/ADAPTIVE_SCHEDULER.md)

Consilium 管理业务任务图、角色选择、依赖和结果校验。角色进程经 Cerebrum 将工作项提交到 AIOS 的 `/agents/submit`，本项目的 Factory 适配器在独立进程池执行查询工作项。AIOS Kernel 调度模型与工具调用，并检查角色的工具权限和请求范围。业务能力限于只读取证与诊断。ThreshCore 提供 Linux 证据接口，Consilium 自带独立工作台。 [AIOS 接入机制与进程审计](competition/aios-multiagent/integration/AIOS_NATIVE_AGENT_FACTORY.md)

### 赛题固定四角色任务图

固定流程用于验证四类 Agent 的分派和协作。四项初始任务没有前置依赖。每组复核等对应的两份结果就绪后发起一次问答，汇总等待全部证据和复核完成。现场串并行基准使用同一张任务图和同一只读后端，仅切换工作者数量。

```mermaid
flowchart TB
    Start["按能力分派四项取证"]
    Disk["磁盘 Agent · 容量和挂载"]
    Log["日志 Agent · 事件和时间窗"]
    Svc["服务 Agent · systemd 状态和故障"]
    Safe["安全 Agent · 权限和审批"]
    DL["磁盘 ↔ 日志 · 问答复核"]
    LS["日志 ↔ 服务 · 问答复核"]
    SS["服务 ↔ 安全 · 问答复核"]
    End["报告汇总与审计导出"]

    Start --> Disk
    Start --> Log
    Start --> Svc
    Start --> Safe
    Disk --> DL
    Log --> DL
    Log --> LS
    Svc --> LS
    Svc --> SS
    Safe --> SS
    DL --> End
    LS --> End
    SS --> End
```

箭头表示任务依赖，复核节点内的双向箭头表示问题和回复的两个方向。实际角色进程、任务状态、消息 ID 和引用证据均可从原始运行轨迹核对。 [麒麟协作审计](competition/aios-multiagent/validation_20261129/adaptive/conclusion/release-timing-02/collaboration-audit.json) · [12 条正式运行及预热原始记录](competition/aios-multiagent/validation_20261129/adaptive/conclusion/release-timing-02/runs.zip)

## 运行与复现

### 快速复现 · 固定证据回放

从仓库根目录运行。准备 Linux 或 WSL2、Python 3.10、Git、curl、iproute2，以及隔离端口 `11435` 上已安装的 `qwen2.5:7b`。脚本可安装锁定的 AIOS 和 Cerebrum 依赖。若 Ollama 在 Windows 宿主，先将 `AIOS_OLLAMA_HOST_OVERRIDE` 设为相应 WSL 网关的 `http://<网关>:11435`。

```bash
export AIOS_REPRO_EVIDENCE_ROOT="$PWD/../consilium-replay-01"
bash competition/aios-multiagent/scripts/repro.sh --fixture
```

输出目录须是新目录。先打开 `workflow/report.json`，查看四角色、三组回复关系和双根因结论。其 `audit` 字段指向逐步记录，含角色运行信息、任务事件、证据引用和判分。这条路径使用发布的固定样例与真实本地推理，无需 ThreshCore 账号。

### 准备与启动

| 组件 | 准备方式与受测环境 |
| --- | --- |
| AIOS 与 Cerebrum | 按环境清单配置源码和 Python 虚拟环境。现场复验的 AIOS 运行于 Ubuntu 22.04 WSL2 x86_64，使用 Python 3.10.12。 |
| Ollama | 本地提供 `qwen2.5:7b`，L3 和 L4 另需 `llama3.1:8b`。隔离模型端点按本机配置设置。现场基准使用 `11435`，双模型和开放留出使用 `11436`。 |
| ThreshCore 后端 | 准备隔离 Linux 实例、普通测试账号（`role=0`）和测试日志。麒麟现场后端与 MariaDB 部署在 QEMU 银河麒麟 V11 LoongArch64 来宾，Ollama 在 Windows 宿主运行。 |

按手册启动 Kernel 与工作台，再打开 `http://127.0.0.1:8766/`。「Linux 自适应诊断」可从服务巡检或跨域取证启动，报告支持查看策略切换、证据链及审计导出。「进阶双根因演练」使用固定证据展示磁盘压力和配置权限两条分支。工作台的历史基准卡片按其标注的运行批次解读。 [环境清单](competition/aios-multiagent/ENV_CHECKLIST.md) · [工作台启动命令](competition/aios-multiagent/DEMO_RUNBOOK.md#工作台进程未启动时) · [麒麟工作台实跑截图](competition/aios-multiagent/validation_20261129/adaptive/conclusion/release-live-04/parent-path-workbench.png)

### 复现入口

固定流程可在 WSL 从仓库根目录启动。根据隔离环境设置 `THRESHCORE_INTEGRATION_BASE`、`THRESHCORE_LOG_PATH`、`THRESHCORE_FIXTURE_ROOT` 及本地测试账号变量。以下示例假设宿主 Ollama 的隔离端口为 `11435`。

```bash
project=competition/aios-multiagent
gateway=$(ip route show default | awk 'NR==1 {print $3}')
export AIOS_OLLAMA_HOST_OVERRIDE="http://${gateway}:11435"
bash "$project/scripts/repro.sh" --preflight
bash "$project/scripts/repro.sh" run
```

麒麟真实取证使用隔离 HTTPS 后端。设置 `KYLIN_BACKEND_BASE`、`KYLIN_VALIDATION_CA` 和 `THRESHCORE_LOG_PATH`。如复测的模型摘要不同于历史锁定版本，同时设置 `KYLIN_EXPECTED_MODEL_DIGEST`，预检会核对实际加载在 Ollama 中的模型版本。以下先验证来宾平台、健康和模型，再分别检查普通账号及工具契约、运行完整只读 workflow。

```bash
live=competition/aios-multiagent/validation_20261129/kylin-live/run.sh
KYLIN_PREFLIGHT_ONLY=1 bash "$live" ../consilium-kylin-preflight "$(git rev-parse HEAD)"
bash "$live" ../consilium-kylin-live "$(git rev-parse HEAD)"
```

| 复现目标 | 入口 |
| --- | --- |
| 麒麟 HTTP 工作台三例、真实后端六组串并行 | [冻结候选版协议和命令](competition/aios-multiagent/validation_20261129/adaptive/conclusion/RELEASE_PROTOCOL.md#现场复现入口) |
| 自适应 CLI、双模型配置及资源检查 | [调度器使用说明](competition/aios-multiagent/integration/ADAPTIVE_SCHEDULER.md) |
| 固定证据串并行配对 | [复现实验入口](competition/aios-multiagent/validation_20261127/disk_log_review_followup/run.sh) |
| 24 例麒麟实采证据的四组对照 | [证据呈现与逐项复核协议](competition/aios-multiagent/validation_20261129/adaptive/conclusion/REVIEW_PROTOCOL.md#复现) |

### 竞赛复验

「Linux 现场取证」选择跨域范围时，会在证据齐全的失败服务上执行三对角色复核。审计记录问题、答复、证据指纹和被采用的根因变更。路径校验需要解释本轮观察到的全部失败操作。

[竞赛复验手册](competition/aios-multiagent/COMPETITION_EVALUATION.md)提供麒麟 16 例采集、四组角色消融、三框架同底座比较及带正确性门槛的现场串并行复验入口。以下指标仍对应各自归档批次。

## 验证结果

### 12 月 8 日四组首轮消融

从隔离麒麟来宾新采集 16 例。冻结观测的 7B 首轮对照中，带协调消息的专员复核严格通过 **11/16**，独立专员 **9/16**，两组单 Agent 各 **8/16**。双根因完整命中为 **3/8、1/8、0/8、0/8**。三组逐项复核均使用 32 次模型调用。 [复验报告、独立干预、逐例结果与原始预测](competition/aios-multiagent/validation_20261208/REPORT.md)

### 12 月 6 日交付回归

从独立检出的副本验证快速入口，Qwen2.5 7B 完成四角色固定证据回放，三个回复均与原问题关联。另采集 8 例麒麟观测，强单 Agent、单 Agent 逐项复核和分角色复核初测分别严格通过 **1/8、2/8、2/8**。修正未验证候选的公开输出后，按原输入回归分别为 **4/8、5/8、6/8**。各组健康误报 **0/2**，证据不足均保留未决。 隔离麒麟 HTTPS 链路也完成一条四角色现场取证，审计核对三组回复及依赖顺序。 [验收报告](competition/aios-multiagent/validation_20261206/REPORT.md)

### 麒麟现场功能与并发性能

下表摘自第 1 组并发实跑 `pair-01-w4.json`，以首个取证节点启动为零点。四项取证启动后，复核依赖各自的两项结果，汇总等待全部复核完成。该次运行的六条问答可按 `reply_to` 核对。 [原始运行包](competition/aios-multiagent/validation_20261129/adaptive/conclusion/release-timing-02/runs.zip)

| 节点 | 启动（秒） | 完成（秒） | 前置节点 |
| --- | ---: | ---: | --- |
| `disk` | 0.000 | 3.701 | 无 |
| `log` | 0.001 | 5.479 | 无 |
| `service` | 0.002 | 7.353 | 无 |
| `safety` | 0.004 | 3.915 | 无 |
| `disk_to_log` | 5.480 | 9.235 | disk、log |
| `log_to_service` | 7.354 | 13.202 | log、service |
| `service_to_safety` | 7.355 | 13.201 | service、safety |
| `summary` | 13.202 | 13.202 | disk、log、service、safety、disk_to_log、log_to_service、service_to_safety |

同批六组端到端配对耗时如下，预热单列在原始汇总。 [原始配对表](competition/aios-multiagent/validation_20261129/adaptive/conclusion/release-timing-02/pairs/summary.json)

| 配对 | 串行（秒） | 并发（秒） | 降幅 |
| --- | ---: | ---: | ---: |
| 1 | 19.29 | 13.65 | 29.24% |
| 2 | 21.70 | 16.12 | 25.72% |
| 3 | 19.71 | 14.24 | 27.77% |
| 4 | 19.52 | 19.64 | -0.65% |
| 5 | 17.90 | 12.57 | 29.76% |
| 6 | 21.37 | 16.68 | 21.97% |


| 验证 | 结果 |
| --- | --- |
| 麒麟 HTTP 工作台，候选提交 `cf13469` | **3/3**。定位真实阻断父路径，健康目标未受邻近失败干扰，证据不足保留人工复核。父路径个案由实际路径观测校验补全，审计记录了结论来源。 |
| 麒麟真实后端串并行，同一 `cf13469` 候选 | **6/6** 组完成。完整工作流的配对耗时降幅中位数 **26.75%**，任务图 **27.25%**。首轮模型网关 502 和最终批次单组轻微变慢均有记录。 |
| 自适应四种策略 | WSL2 和麒麟后端各验证 L1、L2、L1 → L3、L2 → L4，共 **8 条真实调用路径**。双模型复核的模型调用与只读状态均可审计。 |

现场串并行每轮重新从麒麟后端取证，控制提交、模型、环境和评测器，交替安排顺序。每组先计算 `1 − 并发耗时 ÷ 串行耗时`，再取六组的中位数。已有部署经麒麟后端、WSL2 AIOS 和 Windows 本地推理联调，三者同机运行于麒麟尚待验收。 [参赛候选版报告与原始记录](competition/aios-multiagent/validation_20261129/adaptive/conclusion/RELEASE_REPORT.md) · [自适应功能验收与构建记录](competition/aios-multiagent/validation_20261129/adaptive/REPORT.md)

### 跨域根因分工对照

新冻结的 12 例麒麟任务中，强单 Agent、单 Agent 逐项复核、多 Agent 分工严格通过 **1/12、3/12、3/12**，跨域双根因分别为 **0/8、1/8、1/8**。两个复核组在相同局部提示、证据和预算下答对同一个跨域样本。两组各用 28 次模型调用，强单 Agent 用 12 次。单独重放上轮三个已知合并错例，保留并核验模型候选后 **3/3** 恢复正确。该策略在实验入口验证，赛题固定流程与工作台沿用已验收版本。 [实验报告、协议与角色审计](competition/aios-multiagent/validation_20261129/adaptive/conclusion/ROLE_REPORT.md)

### 开放式根因与逐项复核

受测提交 `cb122b1` 对 24 例新采集的麒麟 systemd 观测做冻结回放。四组实际调用同一 Qwen2.5 7B，由同一评分器判定。逐项复核属于评测入口，现场默认策略采用上面的自适应链路。

| 方案 | 严格通过 | 可诊断故障命中 | 路径＋只读挂载双根因 | 健康误报 | 模型调用 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 原动态 | 11/24 | 6/18 | 0/8 | 0/4 | 24 |
| 结构化证据 | 11/24 | 6/18 | 0/8 | 0/4 | 24 |
| 结构化证据＋逐项复核 | 12/24 | 7/18 | 2/8 | 0/4 | 55 |
| 强单 Agent | 10/24 | 9/18 | 2/8 | 3/4 | 24 |

有 5/8 个跨域样本的两路局部复核合起来找全了根因，最终合并保留了 2 例，其余 3 例重新写成报错文件。逐项复核的跨域耗时中位数从原动态的 5.17 秒增至 14.95 秒。强单 Agent 的故障命中仍最高，动态调度在本批健康样本的误报更少。 [实验报告、错例和原始模型响应](competition/aios-multiagent/validation_20261129/adaptive/conclusion/REVIEW_REPORT.md)

### 历史复验与公开集

| 批次 | 结果与范围 |
| --- | --- |
| WSL2 固定流程，`f0cb36c` | 7 个场景重复组成 30 组配对，串行与并发均 30/30 完整通过。双根因场景 10 组的配对中位降幅 36.84%。固定证据结合确定性校验、封闭复核选项与规则汇总。 [同版本复验](competition/aios-multiagent/validation_20261128/candidate-f0cb36c/REPORT.md) · [证据索引](competition/aios-multiagent/validation_20261128/candidate-f0cb36c/evidence-index.json) |
| 固定规则留出 | 12/12 完整通过。另取四例综合判断比较，单角色、四角色独立和四角色加复核分别为 1/4、1/4、2/4。 [合成留出与任务对照](competition/aios-multiagent/validation_20261129/run-cafdb77-01/REPORT.md) |
| 麒麟开放留出 | 20 例候选版动态与强单 Agent 各 9/20。另有 40 例三组对照、16 例独立路径修复及 16 例三组对照，各用其归档口径。 [20 例候选版](competition/aios-multiagent/validation_20261129/adaptive/conclusion/RELEASE_REPORT.md#20-例冻结留出) · [40 例三组](competition/aios-multiagent/validation_20261129/adaptive/conclusion/REPORT.md) · [路径修复](competition/aios-multiagent/validation_20261129/adaptive/conclusion/PATH_REPORT.md) · [16 例三组](competition/aios-multiagent/validation_20261129/adaptive/contrast/REPORT.md) |
| 麒麟独立根因与主动取证 | 八个开放故障中单模型 3/8、四角色加复核 0/8。主动取证的相同调用次数对照中，单 Agent 18/32、四角色加复核 8/32。 [八例任务对照](competition/aios-multiagent/validation_20261129/kylin-live/FOLLOWUP.md#同证据任务对照与独立根因) · [主动取证协议及结果](competition/aios-multiagent/validation_20261129/kylin-live/PAPER_RESULTS.md) |
| RootCauseBench 公开子集 | 四例中，多 Agent 历史流程根因提交命中 1/4。统一单模型输入与 SHA 评分下，Qwen2.5 7B 命中 2/4，额外复测的 Qwen3-Coder 30B 命中 4/4。 [多 Agent 复验](competition/aios-multiagent/validation_20261128/candidate-f0cb36c/REPORT.md) · [单模型评测](competition/aios-multiagent/validation_20261129/model-only-rca/REPORT.md) · [30B 同输入复测](competition/aios-multiagent/validation_20261129/model-only-rca/QWEN3_CODER_REPORT.md) · [样本来源](competition/aios-multiagent/PUBLIC_DATASETS.md) |

跨环境记录按版本、模型、实采或回放及评分方式归档。 [跨环境验证索引](competition/aios-multiagent/validation_20261129/CROSS_ENVIRONMENT.md) · [性能口径审计](competition/aios-multiagent/validation_20261129/metric-audit/README.md)

## 赛题对应

Consilium 参与 2026 年全国大学生计算机系统能力大赛操作系统设计赛中西部与华南区域赛功能挑战赛道，赛题为「智能体操作系统中的多智能体协作技术」。团队为**走到哪算哪**，来自陕西机电职业技术学院，成员为赵文凯、张恩予、刘孜璇。

| 赛题验收点 | 对应证据 |
| --- | --- |
| AIOS SDK 接入、至少四类 Agent、至少四个可并行任务并自动分派 | [Kernel 与 Factory 状态](competition/aios-multiagent/validation_20261129/adaptive/conclusion/release-timing-02/kernel-status.json) · [角色进程及任务分派审计](competition/aios-multiagent/validation_20261129/adaptive/conclusion/release-timing-02/collaboration-audit.json) |
| 至少三组跨角色双向交互、满足前置依赖 | [问题与回复 ID、任务状态及事件](competition/aios-multiagent/validation_20261129/adaptive/conclusion/release-timing-02/runs.zip) |
| 并发总耗时下降不少于 20% | [六组麒麟现场串并行配对](competition/aios-multiagent/validation_20261129/adaptive/conclusion/release-timing-02/pairs/summary.json) |
| 正确完成任务与协作价值 | [麒麟 HTTP 工作台三例](competition/aios-multiagent/validation_20261129/adaptive/conclusion/release-live-04/contest-smoke-summary.json)展示已验收现场流程，[开放留出逐例评分](competition/aios-multiagent/validation_20261129/adaptive/conclusion/review-results/comparison/score.json)记录独立根因命中、误报和错例。复杂根因上的普遍协作优势仍待验证。 |

## 仓库与资料

| 路径 | 内容 |
| --- | --- |
| [integration](competition/aios-multiagent/integration/) | 自适应调度、固定任务图、AIOS Kernel 与 Agent Factory 适配、工作台后端 |
| [web](competition/aios-multiagent/web/) | Consilium 参赛工作台 |
| [adapter](competition/aios-multiagent/adapter/) | ThreshCore 只读取证 API 客户端 |
| [fixtures_v2](competition/aios-multiagent/fixtures_v2/) · [tools](competition/aios-multiagent/tools/) | 固定场景、回放、评分及基准工具 |
| [现场和实验归档](competition/aios-multiagent/validation_20261129/) · [公开数据子集](competition/aios-multiagent/public_data/) | 环境记录、原始轨迹、留出和公开数据来源 |
| [src](src/) | Linux 现场取证所用的 Java 后端源码与测试 |

[技术说明与早期实验索引](competition/aios-multiagent/README_technical_2026-11-27.md) · [固定证据的角色对照](competition/aios-multiagent/validation_20261127/same_evidence_comparison/REPORT.md) · [隔离 Linux 后端的 ENOSPC 故障注入](competition/aios-multiagent/validation_20261125/phase2_live_integration/答辩演示证据记录_2026-11-25.md)

## 许可与贡献

源代码采用 [Apache-2.0](LICENSE)，文档采用 [CC BY-SA 4.0](LICENSE-docs.md)。第三方组件与再分发说明见 [NOTICE](NOTICE)。提交问题或改动见[贡献说明](CONTRIBUTING.md)。
