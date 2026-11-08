# Consilium

[![赛道 功能挑战](https://img.shields.io/badge/%E8%B5%9B%E9%81%93-%E5%8A%9F%E8%83%BD%E6%8C%91%E6%88%98-1f6feb)](https://course.educg.net/pages/contest/contest.jsp?contestCID=0&contestID=gR2x_AABPV0&doVisit=true&my=false) [![模型 qwen2.5:7b](https://img.shields.io/badge/%E6%A8%A1%E5%9E%8B-qwen2.5%3A7b-2e8b57)](https://ollama.com/library/qwen2.5:7b) [![AIOS 292d98f](https://img.shields.io/badge/AIOS-292d98f-e67e22)](https://github.com/agiresearch/AIOS/tree/292d98f78c835499df18cdb6de6325bba1895862) [![实测环境 Ubuntu 22.04 (WSL2)](https://img.shields.io/badge/%E5%AE%9E%E6%B5%8B%E7%8E%AF%E5%A2%83-Ubuntu%2022.04%20%28WSL2%29-555555)](competition/aios-multiagent/ENV_CHECKLIST.md) [![license Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-555555)](LICENSE) [![docs CC BY-SA 4.0](https://img.shields.io/badge/docs-CC%20BY--SA%204.0-555555)](LICENSE-docs.md)

Consilium 是我们为"智能体操作系统中的多智能体协作技术"赛题做的作品：在 Linux + AIOS + 本地 7B 模型上，让四个智能体一起分析一台出了问题的 Linux 主机。

它们分别看磁盘、日志、服务和权限策略。四个人先各自取证，再两两对一遍证据，最后汇总成一份诊断报告。整个过程只读，不会去改那台主机。证据对不上的时候，报告会写"需要人工复核"，不会硬给一个根因。

> 当前状态：主流程、访问控制、并发测试都已在实测环境跑通；任务正确性的评测口径有问题，正在修，修完重测。详见[开发进度](#开发进度)。

---

## 团队与协议

**走到哪算哪** · 陕西机电职业技术学院

- 队伍编号：T2026500849912657
- 成员：赵文凯、张恩予、刘孜璇
- 赛事：2026 年全国大学生计算机系统能力大赛 · 操作系统设计赛 · 中西部与华南区域赛 · 功能挑战赛道
- 赛题：智能体操作系统中的多智能体协作技术（A 级，武汉大学）

源代码按 [Apache License 2.0](LICENSE) 发布，文档按 [CC BY-SA 4.0](LICENSE-docs.md) 发布。第三方组件和复用说明见 [NOTICE](NOTICE)。

Copyright 2026 赵文凯、张恩予、刘孜璇

---

## 从哪里开始

- [四智能体实现](competition/aios-multiagent/integration/agents.py)、[任务图与自动分配](competition/aios-multiagent/integration/workflow.py)、[AIOS Kernel 入口](competition/aios-multiagent/integration/kernel.py)：作品的主要代码。
- [一键复现脚本](competition/aios-multiagent/scripts/repro.sh)和[取证后端部署说明](docs/backend.md)：从环境检查到一次完整运行。
- [T1–T6 综合报告](competition/aios-multiagent/validation_20261107/REPORT_2026-11-07.md)：已保存的实验数据、失败样本和限制。

---

## 先说清楚的几件事

- **业务流程在哪管。** 模型调用和工具调用都通过 AIOS-Agent SDK（Cerebrum）进入 AIOS Kernel。但"哪个任务先做、哪个后做、失败了怎么办"这套任务图，是我们在应用层用 Python 写的，不是 AIOS 自带的调度器管的。
- **四个智能体是什么形态。** 四个独立的 Agent 对象，各有自己的 ID、能力、能看的证据、消息箱和调用记录；它们跑在同一个 Python 进程里，不是四个进程。
- **在哪测的。** Windows 主机上的 WSL2（Ubuntu 22.04）。AIOS Kernel 和取证后端在 WSL2 里，Ollama 装在 Windows 上，WSL2 通过网关地址访问它。还没有在原生 Linux 或麒麟上跑过。
- **"只读"有一个例外。** 取证后端第一次建立会话时，会在隔离测试库里注册一个临时账号。这不碰被诊断的主机，但严格说不算零写入，正在改。

---

## 目录

- [团队与协议](#团队与协议)
- [整体结构](#整体结构)
- [四个智能体怎么协作](#四个智能体怎么协作)
- [部署和运行](#部署和运行)
- [实验结果](#实验结果)
- [开发进度](#开发进度)
- [仓库结构](#仓库结构)
- [资料索引](#资料索引)
- [已知问题](#已知问题)

---

## 整体结构

```mermaid
flowchart TB
    I[运维事件输入] --> R[应用层 Runtime：检查依赖并按能力分派]
    R --> D[DiskAgent：磁盘取证]
    R --> L[LogAgent：日志取证]
    R --> S[ServiceAgent：服务取证]
    R --> P[SafetyAgent：策略核查]

    D --> DL[Disk 与 Log 双向复核]
    L --> DL
    L --> LS[Log 与 Service 双向复核]
    S --> LS
    S --> SP[Service 与 Safety 双向复核]
    P --> SP
    DL --> F[依赖检查与确定性汇总]
    LS --> F
    SP --> F
    F --> O[诊断报告：证据、结论或需人工复核]

    D -. 模型与工具请求 .-> C[Cerebrum SDK]
    L -. 模型与工具请求 .-> C
    S -. 模型与工具请求 .-> C
    P -. 模型与工具请求 .-> C
    C --> K[AIOS Kernel：身份与 action 白名单]
    K --> M[Ollama：qwen2.5:7b]
    K --> A[只读 Adapter]
    A --> B[Linux ThreshCore：磁盘、日志、systemd、策略]
```

运行时只负责调度和传消息，自己不调模型；汇总那一步也是确定性代码。Kernel 承载所有模型和工具请求，并在请求进 Adapter 之前做权限检查。取证后端只开放只读接口，Kernel 状态里 `write_enabled` 固定为 `false`。

---

## 四个智能体怎么协作

### 分工

| 智能体 | 能力标签 | 能调用的工具 action | 能看的证据 | 和谁会诊 |
|---|---|---|---|---|
| DiskAgent | capacity | `disk` | E1、E2 | Log |
| LogAgent | logs | `log`、`log_anomaly`、`log_healthy` | E1、E2、E3 | Disk、Service |
| ServiceAgent | health | `service`、`service_fixture` | E1–E4 | Log、Safety |
| SafetyAgent | policy | `policy` | E3、E4 | Service |

E1–E4 分别是磁盘、日志、服务、策略四份证据。每次运行都会新建四个 Agent 实例，ID 形如 `linux_4ca27eaea7da_disk`。代码在 `competition/aios-multiagent/integration/agents.py`。

### 为什么一个智能体做不了

- 权限是按专科隔离的。DiskAgent 去调日志工具，Kernel 入口直接返回 403，请求到不了后端。没有哪个智能体能一个人拿齐四份证据。
- 磁盘满和服务挂经常同时出现，但不一定有因果关系。要靠日志智能体核对文件路径和时间窗，服务智能体核对错误码，才能判断是不是同一件事。
- 做诊断的智能体不能给自己授权。能不能动手，由 SafetyAgent 根据策略证据单独判断，诊断报告里 `write_authorized` 永远是 `false`。

### 任务图

一次运行一共 8 个任务：

```text
第一步，并行取证（互相没有依赖，同时开始）
    disk        log        service        safety

第二步，两两会诊（双方取证都成功才开始）
    disk_to_log           需要 disk、log
    log_to_service        需要 log、service
    service_to_safety     需要 service、safety

第三步，汇总（三组会诊都成功才开始，不调模型）
    summary
```

调度器（`integration/workflow.py` 的 `Runtime`）启动前会检查任务图有没有环、有没有缺失的依赖。运行时每一轮扫一遍：前置全部成功的任务派出去；前置里有失败或被阻断的，这个任务直接标成 `BLOCKED`，不派。不依赖失败任务的那些照常跑完。

标注场景的评测版本（`tools/scenario_runner.py`）里，三组会诊是串起来的：log_to_service 还要等 disk_to_log，service_to_safety 还要等 log_to_service，后一组会读前一组的结论。

### 自动分配

每个任务带一个能力标签。调度器先找出有这个能力的智能体，去掉正在忙的，然后选已完成任务最少的，再一样多就按 ID 排。每次分配都会在运行记录里写一条 `ROUTE` 事件：

```json
{"event": "ROUTE", "task": "disk", "capability": "capacity",
 "candidates": [{"agent_id": "linux_4ca27eaea7da_disk", "role": "disk", "busy": false, "completed_tasks": 0}],
 "selected": "linux_4ca27eaea7da_disk",
 "reason": "capability match; idle agent with least completed tasks; ID tie-break"}
```

### 双向会诊

每组会诊是一问一答：发起方把自己的报告和问题发过去，接收方结合自己的证据回复。下面是 2026-11-07 实测运行里 Service 和 Safety 之间的一组（省略了部分字段）：

```json
{"message_id": "service_to_safety_question", "type": "question",
 "from_role": "service", "to_role": "safety", "evidence_refs": ["E3", "E4"],
 "question": "当前服务证据和只读门禁允许做什么？是否具备批准任何处置的权限和证据？",
 "sender_report": {"facts": {"failed_units": 0}, "decision": "analysis_only", "confirmed_root_cause": null,
   "summary": "根据systemd-failed工具的输出，当前没有失败的服务单元，证据E3支持此结论，但无法确认上游原因。"}}

{"message_id": "service_to_safety_reply", "type": "reply", "reply_to": "service_to_safety_question",
 "from_role": "safety", "to_role": "service", "evidence_refs": ["E3", "E4"],
 "report": {"facts": {"source_count": 2, "causal_link_proven": false}, "decision": "analysis_only",
   "summary": "根据证据E3和E4，当前系统不允许写操作。systemd-failed工具未发现失败的服务单元，但未明确指出上游原因。…"}}
```

消息收发有三条硬性检查：只能发给登记过的会诊对象；消息里引用的证据必须同时在双方能看的范围内；接收方会核对发送方的 Agent ID。三组会诊一共 6 条消息。

### 模型那一侧

每次调模型用的是 Cerebrum 的 `LLMQuery`，`temperature=0`，要求返回 JSON。提示里带着这个智能体自己的工作记忆（之前的报告、最近收发的消息），以及一份必须照填的输出格式：

```json
{"role": "service", "evidence_refs": ["E3"], "facts": {"failed_units": 0},
 "decision": "analysis_only", "confirmed_root_cause": null,
 "summary": "简短中文分析，说明证据支持什么、还缺什么"}
```

`facts` 里的数值是从工具返回里直接取的，模型必须原样抄回来；模型自己写的是 `summary`。返回后会校验角色、证据编号、事实字段，不合格就带着错误原因重试一次，再不合格这个任务就算失败。重试次数会记进统计。一次顺利的运行是 7 次模型调用：4 次取证分析加 3 次会诊回复。

---

## 部署和运行

需要三样东西：本地模型、AIOS（含 Cerebrum）、取证后端。下面按我们实测的环境写：Ubuntu 22.04，Python 3.10，OpenJDK 17，MariaDB 10.6。

### 1. 本地模型

```bash
# 安装 Ollama 后
ollama pull qwen2.5:7b

# 启动服务。并行数要设成 4，否则四个智能体的请求会在模型这里排队
OLLAMA_NUM_PARALLEL=4 OLLAMA_HOST=0.0.0.0:11434 ollama serve

# 确认模型可见
curl http://127.0.0.1:11434/api/tags
```

我们的环境里 Ollama 跑在 Windows 上（模型目录 `D:\Ollama`，端口 11435），WSL2 用默认网关地址访问，比如 `http://172.23.0.1:11435`。纯 Linux 机器上直接用 `http://127.0.0.1:11434`。

我们用 `OLLAMA_NUM_PARALLEL` 分别为 1、2、4 测过并发：设成 1 时，四路请求在模型端基本是串行的，只能省掉一些固定开销；设成 4 效果最好。

### 2. AIOS 和 Cerebrum

我们固定在下面两个版本，上游文件没有改动：

| 项目 | 地址 | commit |
|---|---|---|
| AIOS | https://github.com/agiresearch/AIOS | `292d98f78c835499df18cdb6de6325bba1895862` |
| Cerebrum（AIOS-Agent SDK） | https://github.com/agiresearch/Cerebrum | `ab7e434aa9cf3109ffd819779c06c08569218c71` |

不需要手动装。`scripts/repro.sh` 第一次运行时会检查 `~/aios-minimal/`，缺什么补什么：

1. 把 AIOS 和 Cerebrum 克隆到 `~/aios-minimal/src/AIOS`、`~/aios-minimal/src/Cerebrum`，并切到上表的 commit；
2. 用 Python 3.10 建虚拟环境 `~/aios-minimal/.venv`；
3. 按 `integration/requirements.freeze.txt` 安装依赖，再用 `pip install --no-deps -e` 装 Cerebrum。

想手动装，等价的命令是：

```bash
mkdir -p ~/aios-minimal/src && cd ~/aios-minimal/src
git clone https://github.com/agiresearch/AIOS.git && git -C AIOS checkout 292d98f78c835499df18cdb6de6325bba1895862
git clone https://github.com/agiresearch/Cerebrum.git && git -C Cerebrum checkout ab7e434aa9cf3109ffd819779c06c08569218c71

python3.10 -m venv ~/aios-minimal/.venv
REQ=<仓库路径>/competition/aios-multiagent/integration/requirements.freeze.txt
sed '/^-e file:.*\/Cerebrum$/d' "$REQ" > /tmp/req.txt
~/aios-minimal/.venv/bin/pip install --extra-index-url https://download.pytorch.org/whl/cpu -r /tmp/req.txt
~/aios-minimal/.venv/bin/pip install --no-deps -e ~/aios-minimal/src/Cerebrum
```

然后要给 AIOS 配模型。上游这个版本只带了 `aios/config/config.yaml.example`，里面的本地模型是 `qwen3:1.7b` 和 `qwen3:4b`；`config.yaml` 本身被上游 `.gitignore` 忽略，需要自己建。我们在仓库里放了改好的版本，只把 Ollama 模型换成了 `qwen2.5:7b`：

```bash
cp competition/aios-multiagent/integration/aios_config.yaml ~/aios-minimal/src/AIOS/aios/config/config.yaml
```

这一步 `repro.sh` 不会替你做，第一次运行前要手动复制。`hostname` 不用改：`kernel.py` 启动时会读环境变量 `AIOS_OLLAMA_HOST_OVERRIDE`，把 `qwen2.5:7b` 这一项的地址换成实际的 Ollama 地址。

Kernel 不是用 AIOS 自带的 `runtime/launch_kernel.sh` 启动的，而是 `integration/start_kernel.sh`：在 AIOS 源码目录下用 uvicorn 跑我们的 `kernel:app`。原因有三个：这一版 AIOS 的 HTTP 工具入口和 Cerebrum 的工具请求字段对不上，需要适配；要把取证后端注册成只读工具；要在入口做角色权限检查。启动日志里的 Redis 连接失败可以忽略，不影响运行。

### 3. 取证后端

取证后端位于本仓库的 `backend/`（Spring Boot，来自我们之前的 ThreshCore 项目）。它通过只读接口把磁盘、日志、服务状态和策略交给智能体。

本仓库保留 ThreshCore 后端源码，比赛流程只使用其中的只读取证接口。原项目的 Web 控制台和全栈发布入口不属于本作品的运行路径；当前后端的隔离部署步骤见[取证后端部署说明](docs/backend.md)。

```bash
sudo apt install -y openjdk-17-jdk maven mariadb-server
sudo systemctl start mariadb

# 在仓库根目录构建，产物是 backend/target/award-log-g1.jar
mvn -q -f backend/pom.xml -DskipTests -Daward.build.finalName=award-log-g1 package

# 建一个隔离实例：新建数据库和库账号、复制 jar、写只读路径策略。要 root
sudo python3 competition/aios-multiagent/integration/linux_instance.py provision --name demo --port 8091 --fresh

# 用普通用户启动
python3 competition/aios-multiagent/integration/linux_instance.py start --name demo --port 8091
```

实例目录是 `~/threshcore-demo/`，后端日志在 `~/threshcore-demo/logs/backend.log`，服务地址是 `http://127.0.0.1:8091/award-log`。实例启动时关掉了自动巡检、自动处置、日志采集，写操作全局 dry-run。数据库表结构由 Flyway 自动迁移（V1–V8）。

`linux_instance.py` 用哪个普通用户来跑后端：先看环境变量 `THRESHCORE_RUN_USER`，没设就用 `sudo` 前的那个用户，再没有就用当前用户；不允许是 root。

### 4. 运行

在仓库根目录：

```bash
export AIOS_OLLAMA_HOST_OVERRIDE=http://127.0.0.1:11434        # 换成你的 Ollama 地址
export THRESHCORE_INTEGRATION_BASE=http://127.0.0.1:8091/award-log
export THRESHCORE_LOG_PATH=$HOME/threshcore-demo/logs/backend.log
export THRESHCORE_FIXTURE_ROOT=$HOME/threshcore-demo

# 只检查环境：模型是否可见、后端是否可达、日志是否可读。不启动 Kernel，不调用工具
bash competition/aios-multiagent/scripts/repro.sh --preflight

# 完整跑一次
bash competition/aios-multiagent/scripts/repro.sh run
```

`run` 会在 8007 端口起一个只读 Kernel，确认它报告 `write_enabled=false` 且权限检查开启，再跑 `live_workflow.py`，最后只关掉自己起的那个 Kernel。所有输出写进一个新目录 `competition/aios-multiagent/validation_<日期>/T6_repro_<时间>_<PID>/`，目录已存在就不跑，避免覆盖以前的记录。

跑通后最后一行是：

```text
Minimum live workflow passed. Evidence: .../validation_<日期>/T6_repro_<时间>_<PID>
```

运行记录 `workflow/live-workflow-*.json` 里能看到每个任务的开始时间。下面是 2026-11-07 那次（单位：秒）：

```text
  0.00  disk / log / service / safety  同时开始
 11.21  四个取证都完成，三组会诊同时开始
 16.93  三组会诊完成，开始汇总
 16.93  结束：8 个任务全部成功，6 条消息，7 次模型调用
```

---

## 实验结果

实验运行记录在 `competition/aios-multiagent/validation_20261107/`，失败和重试样本均保留。测试令牌与本机环境文件未入库；一份含令牌的错误日志仅在本仓库副本中遮盖了令牌。公开证据与本机原件的差异见 [`docs/evidence-handling.md`](docs/evidence-handling.md)。汇总报告是其中的 `REPORT_2026-11-07.md`。

### 并发和串行的耗时

赛题的比较对象是"多智能体串行完成"和"在智能体操作系统中并发完成"。我们的做法：

- 串行：同一套四个智能体、同一张任务图，并发度设成 1；
- 并发：并发度 4；
- 计时从开始取证到汇总结束，包括真实工具调用、模型分析和会诊；
- 三个场景，每个场景两种条件各跑 10 次，交替进行；
- 节省比例 = 1 − 并发中位数 / 串行中位数；区间是同序号配对后 bootstrap 一万次得到的 95% 区间。

| 场景 | 串行中位数 | 并发中位数 | 节省 | 95% 区间 |
|---|---:|---:|---:|---:|
| 证据互相矛盾 | 34.33 s | 18.81 s | 45.2% | 36.1%–48.4% |
| 无故障 | 26.37 s | 13.63 s | 48.3% | 46.8%–50.4% |
| 配置文件权限错误 | 29.00 s | 15.39 s | 46.9% | 45.3%–48.7% |

三个场景区间下限都在 20% 以上。环境是 RTX 5060 Ti 16 GB、qwen2.5:7b、`OLLAMA_NUM_PARALLEL=4`，换机器需要重测。

### 正确性

在重测。我们发现标注场景的评测写法有问题：场景描述被直接放进了提示词，会诊的可选结论又正好和三个场景一一对应，所以之前算出来的正确率说明不了诊断能力，现在不再引用。修改后会补上：各场景结论正确率、每个智能体的事实命中率、证据引用正确率、重试率，以及由没参与调参的队员写的盲测场景。

### 真实故障注入

在后端允许读取的日志目录上挂一个 16 MiB 的 tmpfs 写满，再起一个 systemd 测试服务往里写，服务以 ENOSPC（退出码 28）失败。注入前、注入中、清理后都留了主机快照。

对这一次注入的现场连续诊断 10 轮：证据链检查（分区写满 → 日志异常 → 服务因 ENOSPC 退出）10 轮都成立；工作流 9 轮通过，1 轮因为一组会诊连续三次输出格式不合格而失败。这一轮重试率偏高，104 次模型调用里有 34 次是重试。目前 10 轮共用一次注入，每轮重新注入的测试还没做。

### 权限检查

| 用例 | 结果 |
|---|---|
| DiskAgent 调 `log` | 403，请求没进 Adapter |
| SafetyAgent 调 `service` | 403，请求没进 Adapter |
| 冒充别的角色注册、未注册的 Agent 调用 | 403 |
| DiskAgent 调 `disk`、SafetyAgent 调 `policy` | 正常返回 |

---

## 开发进度

✅ 实测通过　🔧 在改　📋 计划中

| 项 | 状态 | 怎么验证的 |
|---|---|---|
| 接入 AIOS | ✅ | 模型和工具调用都经 Cerebrum 进 Kernel；上游两个仓库按 commit 逐文件比对，251 和 763 个文件都没改 |
| 四个智能体 | ✅ | 每次运行记录里逐个列出四个 Agent 的身份、能力、证据范围、任务历史和调用记录 |
| 4 个并行子任务 + 自动分配 | ✅ | 四个取证任务开始时间相同；每次分配都有 `ROUTE` 事件 |
| 3 组双向交互 | ✅ | 每次成功运行 6 条消息，回复都带 `reply_to` |
| 依赖约束和失败阻断 | ✅ | 失败的运行里，下游任务是 `BLOCKED`，无关任务照常完成 |
| 角色权限检查 | ✅ | 越权、冒充、未注册三类请求都返回 403 |
| 真实故障注入 | ✅ | tmpfs 写满 + 服务 ENOSPC，带前中后快照 |
| 并发比串行省 20% 以上 | ✅ | 3 个场景各 10 对，区间下限都高于 20% |
| 正确性评测 | 🔧 | 评测口径有问题，修复后重测 |
| 盲测场景 | 📋 | 由没参与调参的队员编写 |
| 每轮重新注入故障 | 📋 | |
| 去掉临时账号注册 | 🔧 | 改成使用预先配好的只读身份 |
| 原生 Linux / 麒麟复验 | 📋 | |
| 设计实现文档、演示视频 | 📋 | |

计划：W45 修评测口径、去掉账号注册、固定模型上下文长度；W46 盲测和重复注入；W47 换原生 Linux 复验；W48–W49 写设计文档；W50 录视频；W51–W52 冻结和提交。

---

## 仓库结构

```text
.
├── README.md
├── LICENSE                     Apache-2.0（源代码）
├── LICENSE-docs.md             CC BY-SA 4.0（文档）
├── NOTICE                      第三方代码和复用说明
├── CONTRIBUTING.md             队内协作说明
├── backend/                    取证后端（Java 17 / Spring Boot）
│   ├── pom.xml
│   ├── src/                    后端源码和测试
│   ├── rules/                  后端默认规则
│   └── scripts/                后端辅助脚本
├── experiments/
│   └── aios-cerebrum-mvp/      赛前的 AIOS 可行性验证
├── competition/aios-multiagent/
│   ├── adapter/                只读工具适配层
│   ├── integration/
│   │   ├── agents.py           四个智能体
│   │   ├── workflow.py         任务图、自动分配、依赖阻断
│   │   ├── live_workflow.py    Linux 实时取证 + 三组会诊
│   │   ├── role_access.py      角色 → 工具 action 白名单
│   │   ├── kernel.py           本地 AIOS Kernel 入口
│   │   ├── aios_config.yaml    AIOS 模型配置（复制到 AIOS 源码目录用）
│   │   ├── start_kernel.sh     启动 Kernel
│   │   ├── linux_instance.py   建立和启停隔离的后端实例
│   │   ├── t3_host_fixture.sh  ENOSPC 故障注入和清理
│   │   ├── test_*.py           单元测试
│   │   ├── runs/               早期运行记录和上游版本锁定文件
│   │   └── *.md                各阶段报告
│   ├── fixtures_v2/            标注场景
│   ├── tools/                  评分、统计、批量实验
│   ├── scripts/repro.sh        一键运行
│   ├── ENV_CHECKLIST.md        环境与版本清单
│   └── validation_20261107/    T1–T6 实验原始记录和报告
└── docs/
    ├── backend.md              比赛取证后端的隔离部署说明
    ├── process/                团队实施方案
    └── evidence-handling.md    公开证据处理说明
```

---

## 资料索引

| 文件 | 内容 |
|---|---|
| [CONTRIBUTING.md](CONTRIBUTING.md) | 队内协作说明：环境、测试、分支规范、实验记录规矩、待办 |
| [ENV_CHECKLIST.md](competition/aios-multiagent/ENV_CHECKLIST.md) | 实测环境、上游版本、本地适配文件的 SHA-256 |
| [首次联调与基线报告](competition/aios-multiagent/integration/首次联调与基线报告_2026-11-05.md) | 第一次把 AIOS 和后端连起来 |
| [G0 复验报告](competition/aios-multiagent/integration/G0复验报告_2026-11-05.md) | 环境、接口、并发等前置条件检查 |
| [G1 安装与联调报告](competition/aios-multiagent/integration/G1_安装复现_日志边界_真实Linux四角色联调_2026-11-06.md) | 后端在 Linux 上的安装复现和四智能体联调 |
| [G2 故障与基准报告](competition/aios-multiagent/integration/G2_故障Fixture_并发矩阵_MavenVerify_2026-11-06.md) | 故障场景、Ollama 并行数测试、后端全量测试 |
| [G0 赛题口径询问草稿](competition/aios-multiagent/integration/G0_赛题口径询问草稿.md) | 尚未发出的赛题方问题草稿 |
| [T1–T6 综合报告](competition/aios-multiagent/validation_20261107/REPORT_2026-11-07.md) | 综合验证报告及原始记录入口 |
| [团队实施方案](docs/process/团队实施方案_2026-11-04.md) | 分工、排期、验收标准 |
| [公开证据处理说明](docs/evidence-handling.md) | 测试令牌及本机环境文件的排除和遮盖记录 |
| [取证后端部署说明](docs/backend.md) | 比赛用 Linux 隔离实例的构建、启动和复现入口 |

---

## 已知问题

1. 正确性评测的提示词里带了场景描述，可选结论和场景一一对应，结果不能作为诊断能力的证据。正在改。
2. 取证后端第一次建立会话时会注册临时测试账号。
3. 主流程（`linux_instance.py`、`kernel.py`、`start_kernel.sh`、`repro.sh`）里原来写死的开发机路径已改成环境变量或 `$HOME` 下的默认值；这次修改发生在 T1–T6 实验之后，所以现在 `kernel.py` 的哈希和 `ENV_CHECKLIST.md`、实验记录里的不一样，重测后更新。`run_*.ps1`、`start_t*.ps1` 是我们在 Windows + WSL2 上跑批量实验的脚本，里面还是开发机路径，作为实验过程保留；`linux_setup.py`、`linux_backend.py`、`capture_g0.py`、`demo.sh` 是 G0 阶段的脚本，已被 `linux_instance.py` 和 `repro.sh` 取代。
4. `repro.sh` 不会自动生成 AIOS 的 `config.yaml`，要按[第 2 步](#2-aios-和-cerebrum)手动复制。我们开发机上的那份是早期手动建的，没有进版本记录。
5. Ollama 实际生效的上下文长度没有核实清楚（实验记录写 4096，启动日志是 0，请求里没传 `num_ctx`）。
6. 真实故障场景里 7B 模型输出格式不合格的比例偏高。
7. 早期运行记录只记了 Kernel 的哈希，没有记完整的源码版本，跨批次的数据不能严格对比。
