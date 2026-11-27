# Consilium

[![赛道 功能挑战](https://img.shields.io/badge/%E8%B5%9B%E9%81%93-%E5%8A%9F%E8%83%BD%E6%8C%91%E6%88%98-1f6feb)](https://course.educg.net/pages/contest/contest.jsp?contestCID=0&contestID=gR2x_AABPV0&doVisit=true&my=false) [![模型 qwen2.5:7b](https://img.shields.io/badge/%E6%A8%A1%E5%9E%8B-qwen2.5%3A7b-2e8b57)](https://ollama.com/library/qwen2.5:7b) [![AIOS 292d98f](https://img.shields.io/badge/AIOS-292d98f-e67e22)](https://github.com/agiresearch/AIOS/tree/292d98f78c835499df18cdb6de6325bba1895862) [![实测环境 Ubuntu 22.04 (WSL2)](https://img.shields.io/badge/%E5%AE%9E%E6%B5%8B%E7%8E%AF%E5%A2%83-Ubuntu%2022.04%20%28WSL2%29-555555)](competition/aios-multiagent/ENV_CHECKLIST.md) [![license Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-555555)](LICENSE) [![docs CC BY-SA 4.0](https://img.shields.io/badge/docs-CC%20BY--SA%204.0-555555)](LICENSE-docs.md)

Consilium 是我们为"智能体操作系统中的多智能体协作技术"赛题做的作品：在 Linux + AIOS + 本地 7B 模型上，让四个智能体一起分析一台出了问题的 Linux 主机。

它们分别看磁盘、日志、服务和权限策略。四个人先各自取证，再两两对一遍证据，最后汇总成一份诊断报告。整个过程只读，不会去改那台主机。证据对不上的时候，报告会写"需要人工复核"，不会硬给一个根因。

> 当前实测：7 个场景共 26 组串并行配对，串行和四路并发各 26/26 通过完整评分。双根因场景的 10 组配对耗时中位减少 36.56%，达到赛题 20% 的要求。结果适用于报告中的测试样本与 Ubuntu 22.04 WSL2、`qwen2.5:7b` 环境。

[运行诊断工作台](#网页诊断与审计) · [查看实验结果](#实验结果) · [答辩演示手册](competition/aios-multiagent/DEMO_RUNBOOK.md)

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

## 先说清楚的几件事

- **业务流程在哪管。** Python 应用层管理任务依赖、分派和失败处理。模型请求使用 Cerebrum SDK 的 `LLMQuery`，由带超时的 `/query` 客户端发送给 AIOS Kernel。工具调用使用 Cerebrum SDK 的 `call_tool`。
- **四个智能体是什么形态。** 四个独立的 Agent 对象，各有自己的 ID、能力、能看的证据、消息箱和调用记录；它们跑在同一个 Python 进程里，不是四个进程。
- **在哪测的。** Windows 主机上的 WSL2（Ubuntu 22.04）。AIOS Kernel 和取证后端在 WSL2 里，Ollama 装在 Windows 上，WSL2 通过网关地址访问它。还没有在原生 Linux 或麒麟上跑过。
- **取证与登录。** 取证工具只读。运行使用预先创建的隔离普通用户，后端登录会写入审计记录。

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

[完整设计流程图](docs/assets/flow.svg)包含后续规划，其中虚线的人工审批和受控执行尚未实现。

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

### 多角色协作解决什么问题

- 取证权限按角色分配。DiskAgent 调用日志工具时，Kernel 返回 403，请求到不了后端。任一角色工具白名单都只覆盖部分取证 action。
- 磁盘压力和服务故障可能同时出现。会诊结合挂载、时间窗、报错路径和错误码判断证据能否关联。缺少可比数据时，审计明确记录缺失项。
- SafetyAgent 核对策略证据。比赛工作流只读，处置建议保留在提案中，诊断报告的 `write_authorized` 为 `false`。

同证据对照中，单智能体在配置权限样本上 5/5 正确，在证据矛盾样本上 0/5 正确；四智能体工作流在两项分别为 5/5。对照记录来自修复前版本，两组的调用预算和校验方式有差异。[同证据对照报告](competition/aios-multiagent/validation_20261127/same_evidence_comparison/REPORT.md)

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
OLLAMA_NUM_PARALLEL=4 OLLAMA_HOST=127.0.0.1:11435 ollama serve

# 确认模型可见
curl http://127.0.0.1:11435/api/tags
```

我们的实验使用隔离的 Ollama 端口 11435。原生 Linux 使用本机回环地址。Ollama 跑在 Windows 时，在宿主的 WSL 网关地址上监听 11435，并在 WSL 中将 `AIOS_OLLAMA_HOST_OVERRIDE` 设置为该网关端点。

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

也可从本仓库根目录手动安装：

```bash
repo_dir="$PWD"
mkdir -p ~/aios-minimal/src && cd ~/aios-minimal/src
git clone https://github.com/agiresearch/AIOS.git && git -C AIOS checkout 292d98f78c835499df18cdb6de6325bba1895862
git clone https://github.com/agiresearch/Cerebrum.git && git -C Cerebrum checkout ab7e434aa9cf3109ffd819779c06c08569218c71

python3.10 -m venv ~/aios-minimal/.venv
REQ="$repo_dir/competition/aios-multiagent/integration/requirements.freeze.txt"
sed '/^-e file:.*\/Cerebrum$/d' "$REQ" > /tmp/req.txt
~/aios-minimal/.venv/bin/pip install --extra-index-url https://download.pytorch.org/whl/cpu -r /tmp/req.txt
~/aios-minimal/.venv/bin/pip install --no-deps -e ~/aios-minimal/src/Cerebrum
cd "$repo_dir"
```

然后要给 AIOS 配模型。上游这个版本只带了 `aios/config/config.yaml.example`，里面的本地模型是 `qwen3:1.7b` 和 `qwen3:4b`；`config.yaml` 本身被上游 `.gitignore` 忽略，需要自己建。我们在仓库里放了改好的版本，只把 Ollama 模型换成了 `qwen2.5:7b`：

```bash
cp competition/aios-multiagent/integration/aios_config.yaml ~/aios-minimal/src/AIOS/aios/config/config.yaml
```

这一步 `repro.sh` 不会替你做，第一次运行前要手动复制。`hostname` 不用改：`kernel.py` 启动时会读环境变量 `AIOS_OLLAMA_HOST_OVERRIDE`，把 `qwen2.5:7b` 这一项的地址换成实际的 Ollama 地址。

Kernel 不是用 AIOS 自带的 `runtime/launch_kernel.sh` 启动的，而是 `integration/start_kernel.sh`：在 AIOS 源码目录下用 uvicorn 跑我们的 `kernel:app`。原因有三个：这一版 AIOS 的 HTTP 工具入口和 Cerebrum 的工具请求字段对不上，需要适配；要把取证后端注册成只读工具；要在入口做角色权限检查。启动日志里的 Redis 连接失败可以忽略，不影响运行。

### 3. 取证后端

取证后端就是本仓库根目录下的 Java 项目（Spring Boot，来自我们之前的 ThreshCore 项目）。它通过只读接口把磁盘、日志、服务状态和策略交给智能体。

`frontend/` 保留原 ThreshCore 界面源码。比赛工作台由 `competition/aios-multiagent/web/` 提供页面，Python 服务 `integration/dashboard.py` 启动诊断并提供审计下载。

```bash
sudo apt install -y openjdk-17-jdk maven mariadb-server
sudo systemctl start mariadb

# 在仓库根目录构建，产物是 target/award-log-g1.jar
mvn -q -DskipTests -Daward.build.finalName=award-log-g1 package

# 建一个隔离实例：新建数据库和库账号、复制 jar、写只读路径策略。要 root
sudo python3 competition/aios-multiagent/integration/linux_instance.py provision --name demo --port 8091 --fresh

# 用普通用户启动
python3 competition/aios-multiagent/integration/linux_instance.py start --name demo --port 8091
```

实例目录是 `~/threshcore-demo/`，后端日志在 `~/threshcore-demo/logs/backend.log`，服务地址是 `http://127.0.0.1:8091/award-log`。实例启动时关掉了自动巡检、自动处置、日志采集，写操作全局 dry-run。数据库表结构由 Flyway 自动迁移（V1–V8）。

`linux_instance.py` 用哪个普通用户来跑后端：先看环境变量 `THRESHCORE_RUN_USER`，没设就用 `sudo` 前的那个用户，再没有就用当前用户；不允许是 root。

### 4. 运行

#### 网页诊断与审计

网页入口提供四路取证、任务分派与依赖、三组双向会诊、证据索引和审计 JSON 下载。默认打开 2026-11-07 的历史记录。新运行带独立编号和链接。

完成前面的 AIOS、7B 模型和隔离取证后端配置后，从仓库根目录启动以下两个进程。使用同一个 Linux shell 配置共享的角色令牌与预置普通用户凭证，避免把账号密码写进命令历史。

```bash
export AIOS_ROLE_REGISTRATION_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
read -r -p '隔离后端普通账号: ' THRESHCORE_INTEGRATION_USERNAME
read -rs -p '账号密码: ' THRESHCORE_INTEGRATION_PASSWORD
printf '\n'
export THRESHCORE_INTEGRATION_USERNAME THRESHCORE_INTEGRATION_PASSWORD
export THRESHCORE_INTEGRATION_BASE=http://127.0.0.1:8091/award-log
export THRESHCORE_LOG_PATH="$HOME/threshcore-demo/logs/backend.log"
export THRESHCORE_LINUX_MODE=1 AIOS_INTEGRATION_PORT=8007
export AIOS_OLLAMA_HOST_OVERRIDE=http://127.0.0.1:11435
export AIOS_RUN_DIR="$(mktemp -d)"
bash competition/aios-multiagent/integration/start_kernel.sh &
kernel_pid=$!
trap 'kill "$kernel_pid" 2>/dev/null || true' EXIT
curl -fsS --retry 15 --retry-connrefused --retry-delay 1 http://127.0.0.1:8007/integration/status
unset THRESHCORE_INTEGRATION_USERNAME THRESHCORE_INTEGRATION_PASSWORD
"$HOME/aios-minimal/.venv/bin/python" -m uvicorn dashboard:create_app --factory \
  --app-dir competition/aios-multiagent/integration --host 127.0.0.1 --port 8765
```

在浏览器打开 `http://127.0.0.1:8765`，选择「Linux 现场取证」或「进阶双根因演练」，然后点击「开始运行」。Windows Ollama 运行在 WSL 宿主时，将模型地址换成宿主网关的 11435 端口。网页服务以单进程运行，审计默认保存到 `~/.consilium/audit/`，也可通过 `CONSILIUM_AUDIT_DIR` 指定目录。答辩环境的 8766 工作台配置见[演示手册](competition/aios-multiagent/DEMO_RUNBOOK.md)。

#### 命令行复现

在仓库根目录运行。用隔离后端的注册页面或管理员提供的账号预先创建普通用户（`role=0`），再通过本地凭证来源向当前 Linux shell 注入 `THRESHCORE_INTEGRATION_USERNAME` 和 `THRESHCORE_INTEGRATION_PASSWORD`。预检无需凭证，首次取证时才会实际登录。

```bash
export AIOS_OLLAMA_HOST_OVERRIDE=http://127.0.0.1:11435        # 跨 WSL 时改成宿主网关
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

| 检查 | 结果 | 记录 |
|---|---|---|
| 修复版全量复验 | 7 个样本、26 组配对。串行与四路并发各 26/26 通过完整评分 | [复验报告](competition/aios-multiagent/validation_20261127/disk_log_review_followup/REPORT.md) |
| 双根因性能 | 串行和并发各 10/10 正确，耗时中位数分别为 29.318 秒和 18.950 秒。配对耗时中位减少 36.56%，95% bootstrap 区间为 32.75%–38.52% | [双根因基准](competition/aios-multiagent/validation_20261127/disk_log_review_followup/verified_results/dual_cause/benchmark-summary.json) |
| 原误报样本回归 | 库存导出的四路并发完整审计由 1/5 提高到 5/5。新增观测样本的 10 次运行均正确区分挂载冲突与时间窗缺失 | [复核纠错](competition/aios-multiagent/validation_20261127/disk_log_review_followup/REPORT.md#重点样本复验) |
| 真实后端故障 | 16 MiB tmpfs 写满，systemd 测试服务因 ENOSPC 失败。四次真实工具取证、六条会诊消息、根因链检查通过，测试夹具已清理 | [T3 与 T4 记录](competition/aios-multiagent/validation_20261125/phase2_live_integration/答辩演示证据记录_2026-11-25.md) |
| 角色权限 | 跨角色调用、冒用角色和未注册调用均返回 403。代表性越权请求未进入 Adapter，合法对照调用成功 | [角色范围复验](competition/aios-multiagent/validation_20261125/phase2_live_integration/t4_single_role_scope_current_bb71be554c77/single-role-scope-summary.json) |
| 工作台 | Linux 现场取证与进阶双根因演练均完成过接口验收，审计 JSON 已下载并核对 | [工作台验收](competition/aios-multiagent/validation_20261127/cross_scenario_df4da4e/REPORT.md#工作台端到端验收) |

串并行基准使用相同的四角色工作流与固定合成证据，按一和四个 worker 配对计时。评测同时核对角色事实、会诊结论、证据引用、根因和适用的审批依赖。真实后端试验单独记录实际工具取证与故障根因。最新基准使用提交 `fdcffc3`，模型和运行文件哈希见[环境清单](competition/aios-multiagent/validation_20261127/disk_log_review_followup/verified_results/source-manifest.json)。

[此前 30 组跨场景复验](competition/aios-multiagent/validation_20261127/cross_scenario_df4da4e/REPORT.md)和 [11 月 7 日 T1–T6 历史实验](competition/aios-multiagent/validation_20261107/REPORT_2026-11-07.md)保留各自的版本、失败样本与测量口径。工作台的历史基准面板显示 11 月 7 日归档数据。

---

## 开发进度

| 项目 | 当前状态 |
|---|---|
| 四个 Agent、四路自动分派、三对双向会诊、依赖检查 | 已在 WSL2 运行，通过任务与消息记录可逐项核对 |
| 实际工具取证和角色权限 | 隔离后端现场取证、受控 ENOSPC 和角色权限对照已实测 |
| 正确性及并发效果 | 最新版覆盖 7 个固定或新增样本。主场景 10 组配对达到 20% 指标 |
| 工作台及答辩复现 | 已提供工作台、审计导出和[演示手册](competition/aios-multiagent/DEMO_RUNBOOK.md) |
| 扩大验证范围 | 干净机器从零部署、原生 Linux 或麒麟复验、更多真实故障和独立盲测待补 |

---

## 仓库结构

```text
.
├── README.md
├── LICENSE                     Apache-2.0（源代码）
├── LICENSE-docs.md             CC BY-SA 4.0（文档）
├── NOTICE                      第三方代码和复用说明
├── CONTRIBUTING.md             队内协作说明
├── pom.xml                     取证后端（Java 17 / Spring Boot）
├── src/                        后端源码和测试
├── frontend/                   原 ThreshCore 界面源码（非比赛工作流入口）
├── rules/                      后端默认规则
├── scripts/                    后端部署脚本
├── experiments/
│   └── aios-cerebrum-mvp/      赛前的 AIOS 可行性验证
├── competition/aios-multiagent/
│   ├── adapter/                只读工具适配层
│   ├── integration/
│   │   ├── agents.py           四个智能体
│   │   ├── workflow.py         任务图、自动分配、依赖阻断
│   │   ├── live_workflow.py    Linux 实时取证 + 三组会诊
│   │   ├── dashboard.py        诊断工作台接口与审计导出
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
│   ├── web/                    赛题工作台页面
│   ├── tools/                  评分、统计、批量实验
│   ├── scripts/repro.sh        一键运行
│   ├── ENV_CHECKLIST.md        环境与版本清单
│   ├── validation_20261107/    T1–T6 历史记录
│   ├── validation_20261125/    当前集成路线的真实后端与 ACL 证据
│   └── validation_20261127/    跨场景、同证据对照与纠错复验
└── docs/
    ├── assets/                 流程图
    ├── process/                团队实施方案
    └── threshcore/             后端的功能、部署说明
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
| [最新复验报告](competition/aios-multiagent/validation_20261127/disk_log_review_followup/REPORT.md) | 当前完整评分、耗时、代码版本和原始记录 |
| [答辩演示手册](competition/aios-multiagent/DEMO_RUNBOOK.md) | 环境检查、工作台操作与复现命令 |
| [T1–T6 综合报告](competition/aios-multiagent/validation_20261107/REPORT_2026-11-07.md) | 综合验证报告及原始记录入口 |
| [团队实施方案](docs/process/团队实施方案_2026-11-04.md) | 分工、排期、验收标准 |
| [完整设计流程图](docs/assets/flow.svg) | 包含尚未实现的规划部分 |
| [公开证据处理说明](docs/evidence-handling.md) | 测试令牌及本机环境文件的排除和遮盖记录 |
| [取证后端文档](docs/threshcore/) | 原项目的功能和部署文档 |

---

## 已知问题

1. 当前结果来自 WSL2、`qwen2.5:7b` 和报告所列样本。固定证据复验覆盖已有故障类别，更多真实故障和独立盲测仍待补充。
2. 工作流只调用只读工具。Kernel 使用普通账号登录，后端会写入登录审计。专用现场验证脚本可在受限的隔离测试库创建测试账号。
3. `repro.sh` 需要提前准备 AIOS 的 `config.yaml`，按[第 2 步](#2-aios-和-cerebrum)手动复制。部分历史批处理脚本保留开发机路径，新实验使用演示手册与各报告提供的复现命令。
4. 运行记录按各自提交和模型配置解读。11 月 27 日跨场景批次的 Ollama 运行记录显示上下文长度为 4096，其他批次按对应清单核对。
