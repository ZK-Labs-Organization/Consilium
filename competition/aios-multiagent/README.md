# AIOS × ThreshCore 四角色多智能体协作

本目录是 ThreshCore 原项目中的比赛实现与实验材料，面向 2026 年操作系统设计赛“智能体操作系统中的多智能体协作技术”。它使用 AIOS 管理模型与工具调用，在 Python 应用层编排四角色协作流程，并通过 ThreshCore 读取 Linux 主机证据。

> Ollama 模型文件不存放在仓库中。当前实验使用本机 Ollama 提供的 `qwen2.5:7b`；提交代码时只记录模型名称、服务配置和复现方法，不提交模型权重。

## 系统做什么

系统面向磁盘、日志、服务状态和安全策略相互关联的运维事件，组织四个独立角色：

| Agent | 职责 | 允许的工具 action |
|---|---|---|
| `disk` | 检查磁盘和挂载状态 | `disk` |
| `log` | 检查日志事实和异常 | `log`、`log_anomaly`、`log_healthy` |
| `service` | 检查服务状态与失败原因 | `service`、`service_fixture` |
| `safety` | 核查证据范围和处置权限 | `policy` |

四项基础取证任务可并行执行；随后由 disk/log、log/service、service/safety 三组角色进行双向复核；最后汇总证据、依赖状态与不确定性。证据不足时保持 `analysis_only`，不编造根因。

### 进阶双根因样本

工作台顶部可在 Linux 现场取证与固定场景演练之间切换。双根因演练只接受角色 ACL 已启用的只读 AIOS Kernel。

处置提案会先要求写入进程重开活动日志，再把关闭的文件复制到独立许可挂载点并校验摘要，之后才复核磁盘空间。配置权限修复和服务重启属于另一条审批依赖分支；最终核验等待两条分支完成。

`fixtures_v2/dual_cause_pressure_001/scenario.json` 扩展了现有合成任务：批处理活动日志造成根分区压力，而业务服务在磁盘耗尽前因配置权限错误失败。系统必须区分两条故障链，不能用“清日志”解释服务故障；活动日志和审计日志保护规则也会限制候选方案。程序按三轮复核结果组装 proposal-only DAG，磁盘与配置处置分成独立分支，各自经过预览/审批门，服务重启依赖权限变更，恢复验证依赖两条分支完成。没有审批时不执行写操作。

新增场景由 `tools/scenario_runner.py` 运行，`tools/score_scenarios.py` 检查两项根因、角色证据、三轮复核、DAG 依赖和写操作审批门。当前仓库中的 T2/T5 汇总不包含该样本；只有使用目标 AIOS/7B 环境重新运行并保留原始记录后，才能报告该场景的正确率和耗时。

2026-11-25 在修复前提交 8a6be16 上的基线为串行 9/10、四路并发 0/10，虽然计时节省 33.62%，但正确性不通过。随后对修复候选版重新运行 10 对：串行与四路并发均 10/10 正确，中位耗时分别为 28.584 秒和 19.722 秒，配对中位节省 33.34%，bootstrap 95% 区间为 30.61%–36.21%，汇总标记 meets_20_percent_threshold=true。此结果限于同一固定场景，源码哈希、原始记录和环境说明见 [答辩演示证据记录_2026-11-25.md](validation_20261125/phase2_live_integration/答辩演示证据记录_2026-11-25.md)。
2026-11-25 同日使用当前提交 6b68e98 在隔离 ThreshCore 后端复跑 T3：tmpfs 写满触发真实 ENOSPC，4 次后端工具取证、10 次模型调用、6 条双向消息，根因链四项检查全通过，write_authorized=false，清理 verified。原始记录见答辩证据报告中的当前候选版 T3 复跑部分。
随后在提交 bb71be5 上运行当前 Kernel 的 T4 ACL 对照：disk、log、service、safety 四种角色分别受 action 白名单限制，没有单一角色覆盖四类必需取证 action；合法控制成功，disk→log 和 safety→service 越权均返回 403，拒绝请求进入后端工具的次数为 0。该结果证明当前角色 ACL 下需要跨角色取证，不等同于证明一个拥有全部权限的通用 Agent 无法完成任务。原始审计见答辩证据报告中的当前候选版 T4 对照部分。

### Linux 后端真实联调

`integration/run_phase2_live.py` 连接 WSL 中的 Linux ThreshCore、AIOS Kernel 和本地 `qwen2.5:7b`。单次运行会校验隔离数据库名、创建随机 role=0 测试账号、生成角色注册令牌、启动只读验证 Kernel，完成四路取证和三组双向会诊，再停止本次 Kernel。测试账号记录保留在隔离测试库中；密码和令牌只在进程环境传递，不写入文件。每次运行的工作流 JSON、模型/工具调用、角色 ACL 事件、并发记录、源码哈希及环境清单写入新的独立结果目录。

```bash
"$HOME/aios-minimal/.venv/bin/python" integration/run_phase2_live.py
```

要通过本地工作台的“现场取证”入口运行，可用 `--start-workbench-kernel` 启动与 8766 端口工作台配置匹配的只读 Kernel；命令会从该本机工作台进程读取既有角色令牌，不会显示令牌。启动命令打印 Kernel 元数据目录；不再使用时，将该目录传给 `--stop-workbench-kernel --output-dir <元数据目录的父目录>`。

这项真实联调只证明当前 Linux 后端上四个只读工具、AIOS 模型调用、角色 ACL、任务依赖与审计路径可完整运行。单次现场运行不等同于串行对照基准，也不用于声称达到赛题要求的 20% 加速目标。

## 架构与边界

```text
Python 应用工作流：角色分派、DAG 依赖、双向消息、汇总
        │ LLM 与工具请求
        ▼
Cerebrum 请求类型与工具 SDK → AIOS Kernel（本地 `/query` 兼容入口、角色/action ACL）
        │ 只读工具 syscall
        ▼
Adapter → Linux ThreshCore 后端 → 磁盘、日志、systemd 与策略证据
        ▲
        └── AIOS 模型请求 → Ollama `qwen2.5:7b`
```

- **业务 DAG 由应用层 Python 工作流管理**；AIOS Kernel 承载模型和工具 syscall。不要把业务流程描述成 AIOS 上游 Kernel 原生调度。
- 模型调用使用 Cerebrum `LLMQuery` 生成请求，通过线程独立的 HTTP Session 发送到 `/query`。连接与读取超时分别为 5 秒和 180 秒。HTTP 请求失败会进入 Agent 调用记录，模型输出校验失败走既有的纠正重试流程。工具调用使用 Cerebrum `call_tool`。
- 本地 Kernel 在进入 ThreshCore Adapter 前按 Agent 角色校验 action；越权请求返回 HTTP 403 并记审计事件。
- 业务工具 action 为只读；当前 Kernel 状态报告 `write_enabled=false`。比赛流程没有接入 ThreshCore 写提案、审批、写执行或恢复链路。
- 四 Agent、角色 ACL、工作流、Adapter 和 ThreshCore 相关支持代码位于本比赛目录及原项目的少量后端文件中；AIOS/Cerebrum 上游版本与本地适配清单见 [`ENV_CHECKLIST.md`](ENV_CHECKLIST.md)。

## 当前实测环境

2026-11-27 在修复版本 `25b0745` 上用 `qwen2.5:7b` 测量五个固定样本，共 30 组串并行配对。串行和四路并发各 30/30 正确，累计耗时从 771.073 秒降至 506.345 秒，减少 34.33%。各场景配对中位耗时节省为 24.91%–43.73%。账务导出留出样本的 95% 估计区间下界为 16.57%。[跨场景复验报告](validation_20261127/cross_scenario_df4da4e/REPORT.md)

已验证的组合是 Windows 主机上的 Ubuntu 22.04 WSL2：AIOS 和 Linux ThreshCore 后端运行在 WSL2 中；Ollama 在 Windows 主机运行，WSL 通过主机网关访问。当前实验使用 `qwen2.5:7b`，并发基准使用 `OLLAMA_NUM_PARALLEL=4`。

模型权重不在仓库中。新环境需自行安装 Ollama 并准备 `qwen2.5:7b`，再通过 `AIOS_OLLAMA_HOST_OVERRIDE` 配置 AIOS 可访问的模型服务地址。此结果不是原生物理 Linux、麒麟或 LoongArch 环境验收。

## 复现最小工作流

在 WSL 项目根目录设置实际 Linux ThreshCore 地址和可读日志路径：

完整运行需要从本地凭证来源注入 `THRESHCORE_INTEGRATION_USERNAME` 和 `THRESHCORE_INTEGRATION_PASSWORD`，账号须预先创建于隔离测试实例且为普通用户（`role=0`）。预检可在无凭证时执行，只记录凭证是否已配置。Kernel 首次调用只读工具时实际登录。

```bash
export AIOS_OLLAMA_HOST_OVERRIDE=http://127.0.0.1:11435 # Windows 宿主运行时改用 WSL 网关
export THRESHCORE_INTEGRATION_BASE=http://127.0.0.1:8091/award-log
export THRESHCORE_LOG_PATH=<ThreshCore策略允许读取的Linux日志路径>
export THRESHCORE_FIXTURE_ROOT=<隔离测试根目录>

bash competition/aios-multiagent/scripts/repro.sh --preflight
bash competition/aios-multiagent/scripts/repro.sh run
```

脚本为每次运行创建新的 `validation_<日期>/T6_repro_<批次>/` 目录，拒绝覆盖旧证据目录，也拒绝把新输出写入历史 `integration/runs/`。复现前应查看 [环境清单](ENV_CHECKLIST.md)；实验结果和已知限制见 [T1–T6 综合验证报告](validation_20261107/REPORT_2026-11-07.md)。

## 当前实验结果

- T2：三个固定 fixture 的最后一轮均通过；早期轮次保留了 schema 不合格和评分失败记录。
- T3：16 MiB tmpfs 实际写满，systemd 测试服务因 ENOSPC 失败；同一故障现场重复运行 10 轮，根因链检查 10/10 支持，工作流 9/10 通过。
- T4：角色/action 越权用例被拒绝，HTTP 403，拒绝请求未进入 Adapter。
- T5：三个 fixture、三种执行条件、每组 10 次，共 90 次端到端运行；`multi4` 相对 `multi1` 的中位耗时下降 45.20%–48.30%，bootstrap 区间下界均超过 20%。最终场景答案正确 80/90，不能把工作流成功等同于结论正确。
- T6：四 Agent 流程在当前 WSL2 环境运行成功；完整运行记录和时间见综合报告。

上述数据只适用于报告所述模型、配置、fixture 和 WSL2 主机；不代表开放场景正确率或其他硬件上的性能。

## 只读边界与认证副作用

历史 T3/T4/T5/T6 运行曾由 Kernel 自动注册随机测试账号；5 次注册事件及其留在隔离测试库中的事实保留在历史证据中。当前工作树已改为必须提供预先创建的隔离普通用户（`role=0`），不再调用注册接口；缺少凭证时运行器会在启动前失败，登录响应若不是普通用户也会被拒绝。Kernel 只在首次取证或后端返回 401 后登录，不再每 15 分钟主动重登。

这项修改尚未在真实 WSL/ThreshCore 环境复跑。后端登录接口会写 LOGIN 审计记录，因此当前代码只能表述为“业务工具仅允许只读 action、不会自动注册账号”；不能表述为“数据库绝对零写入”。真实复跑需使用隔离测试实例并核对运行前后的用户表、审计记录与业务数据。此前 11 月 7 日的实验结果属于旧 Kernel 版本，不作为本次修改的运行证明。

## 报告与证据

- [答辩演示与复现](DEMO_RUNBOOK.md)包含环境检查、工作台操作顺序、评分点和命令行复现。
- [2026-11-27 跨场景复验](validation_20261127/cross_scenario_df4da4e/REPORT.md)保留修复前后的正确性、耗时及原始配对记录。
- [单智能体与四智能体同证据对照](validation_20261127/same_evidence_comparison/REPORT.md)记录两个新样本上最终诊断与完整审计的差异。
- [磁盘与日志复核纠错及验收](validation_20261127/disk_log_review_followup/REPORT.md)记录发现的误报、修复方式、缺失时间窗样本及复验。
- 分阶段记录：`integration/` 下的首次联调、G0、G1、G2 报告。
- T1–T6 总报告：`validation_20261107/REPORT_2026-11-07.md`。
- T2–T5 分项报告：`validation_20261107/T2_multiscenario/`、`T3_host_injection/`、`T4_role_acl_attempt_02/`、`T5_benchmark/`。
- T1 运行记录聚合：`validation_20261107/T6_final/T1_aggregate/`。

公开仓库已排除测试角色令牌和本机 `fixture.env`，并在一份错误日志副本中遮盖令牌；本机原始文件保留。公开记录中的测试环境路径和账号标识用于核对运行现场，不应当作生产配置使用。具体处理见仓库根目录的 `docs/evidence-handling.md`。
