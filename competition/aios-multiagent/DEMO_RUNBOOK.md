# Consilium 答辩演示与复现

## 1. 开场前检查

在已部署的 Ubuntu 22.04 WSL2 环境中执行以下命令。模型运行在 Windows 宿主机，AIOS Kernel 和隔离 ThreshCore 后端运行在 WSL。若更换机器，先按 [环境清单](ENV_CHECKLIST.md) 准备 AIOS、Cerebrum、Ollama 和隔离后端，再将下面的地址改为本机配置。

```bash
gateway=$(ip route show default | awk 'NR==1 {print $3}')
curl -fsS --max-time 5 "http://${gateway}:11435/api/tags"
curl -fsS --max-time 5 http://127.0.0.1:8098/award-log/actuator/health
curl -fsS --max-time 5 http://127.0.0.1:8004/integration/status
curl -fsS --max-time 5 http://127.0.0.1:8766/ -o /dev/null
```

模型列表应包含 `qwen2.5:7b`，后端应返回 `UP`，Kernel 应报告 `role_acl_enabled=true` 和 `write_enabled=false`。运行耗时对照前，从 Ollama 启动记录核对 `OLLAMA_NUM_PARALLEL=4`。模型端口不可达时，先恢复模型服务再启动演示。

### WSL 访问不到模型时

Windows 上的 Ollama 桌面服务可能只占用 11434。先用 `Get-NetTCPConnection -State Listen -LocalPort 11435` 确认 WSL 专用端口空闲，再在 PowerShell 用本机模型目录启动服务。本次机器用的是 `D:\Ollama`。

```powershell
$wslIp = Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object InterfaceAlias -match 'WSL' |
    Select-Object -First 1 -ExpandProperty IPAddress
$env:OLLAMA_HOST = "${wslIp}:11435"
$env:OLLAMA_NUM_PARALLEL = '4'
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_MODELS = 'D:\Ollama'
ollama serve
```

保持该终端运行，再回到 WSL 检查 `/api/tags`。

### 工作台进程未启动时

如果只有 8004 Kernel 未启动，使用现有工作台同一份本地配置。在仓库根目录执行：

```bash
"$HOME/aios-minimal/.venv/bin/python" \
  competition/aios-multiagent/integration/run_phase2_live.py --start-workbench-kernel
```

这个命令使用已配置的 8766 工作台作为配置来源，并在隔离测试库创建普通测试账号。需要清理本次启动的 Kernel 时，将命令输出的元数据目录的父目录传给 `--stop-workbench-kernel --output-dir`。

如果从空闲端口启动一套新的工作台，先为隔离实例配置普通账号、获准读取的日志路径和夹具根目录。两个进程从同一终端继承 `AIOS_ROLE_REGISTRATION_TOKEN`，其值由本地环境提供。

```bash
project=competition/aios-multiagent
export AIOS_OLLAMA_HOST_OVERRIDE="http://${gateway}:11435"
export THRESHCORE_INTEGRATION_BASE=http://127.0.0.1:8098/award-log
export THRESHCORE_LINUX_MODE=1
# 从本地配置设置 THRESHCORE_INTEGRATION_USERNAME、THRESHCORE_INTEGRATION_PASSWORD、
# THRESHCORE_LOG_PATH、THRESHCORE_FIXTURE_ROOT 和 AIOS_ROLE_REGISTRATION_TOKEN。
session_dir=$(mktemp -d)
AIOS_INTEGRATION_PORT=8004 AIOS_RUN_DIR="$session_dir/kernel" \
  bash "$project/integration/start_kernel_validation.sh" &
kernel_pid=$!
trap 'kill "$kernel_pid" 2>/dev/null || true' EXIT
CONSILIUM_KERNEL_URL=http://127.0.0.1:8004 CONSILIUM_AUDIT_DIR="$session_dir/audit" \
  "$HOME/aios-minimal/.venv/bin/python" -m uvicorn dashboard:create_app \
  --factory --app-dir "$project/integration" --host 127.0.0.1 --port 8766
```

退出工作台进程后关闭该终端以停止本次启动的 Kernel。审计记录保存在命令创建的 `session_dir/audit` 目录。

## 2. 工作台演示顺序

在 Windows 浏览器打开 [Consilium 工作台](http://localhost:8766/)。

1. 选择「Linux 现场取证」，点击「开始运行」。在协作运行日志里展示磁盘、日志、服务、策略四个取证任务的分派和开始时间。
2. 在「智能体会诊」核对磁盘与日志、日志与服务、服务与安全各自的提问和回复。沿证据编号回到「证据与模型调用」，展开工具响应、模型输出校验和重试记录。
3. 查看诊断结论，点击「导出完整审计」。用运行编号将导出文件与现场展示对应。当前机器健康时，现场结果可能只有观察结论。ENOSPC 根因演示使用 [已归档的真实后端故障证据](validation_20261125/phase2_live_integration/答辩演示证据记录_2026-11-25.md)。
4. 切换「进阶双根因演练」再运行一次。预期区分日志增长引起的磁盘压力、配置文件权限引起的服务失败，并展示两个分支的处置提案和审批依赖。该模式读取固定合成证据，处置停在提案阶段。
5. 展示当前版配对基准时，打开 [11 月 27 日跨场景复验报告](validation_20261127/cross_scenario_df4da4e/REPORT.md)。工作台「串并行基准」区标注的是 11 月 7 日的历史实验。

现场运行超过演示时间时，可点「历史记录」回看工作台自带的 T6 历史记录，同时打开对应当前版的 JSON 核对细节。每种记录的来源和测试版本以文件清单为准。

### 三轮复现的协作案例

答辩时先展示本例的冻结评测，再切到工作台的现场取证。评测编号为 **haa7fe88ea6**，同一份麒麟服务观测分别交给独立专员和收到协调消息的专员。两组的角色、证据与模型调用次数一致。三轮中独立组都保留「原因待查」，协作组都确认两个根因。

| 步骤 | 展示内容 |
|---|---|
| 找到失败操作 | 服务状态 E3 显示失败。A2 记录读取 `snapshots/manifest.json` 返回 ENOENT，读取 `secrets/config` 返回 EACCES。 |
| 查看协调消息 | 首轮原始记录中的 `operation_review_2_question` 把 `secrets/config` 的权限异常候选交给专员复核。 |
| 从候选追到实际阻断点 | A3 的路径观测支持 `secrets` 目录阻断访问，也支持 `snapshots` 目录缺失。最终证据链为每个根因同时保留服务状态、失败操作和实际阻断点。 |

[首轮逐案评分](validation_20261208/ablation/score.json) · [首轮原始记录](validation_20261208/ablation/predictions.zip) · [三轮汇总](validation_20261208/REPORT.md)

## 3. 被问到赛题要求时看哪里

| 赛题要求 | 证据位置 |
|---|---|
| 四种 Agent 与四项并行取证 | 实时任务分派、四个角色的工具或模型记录 |
| 三对双向交互与前置依赖 | 会诊的提问和回复、任务开始与完成时间、依赖图 |
| 可追溯的正确性 | T3 真实工具来源、根因链四项检查、场景基准评分 |
| 20% 的耗时门槛 | 同一场景的串行和四路并发配对汇总，同时核对各组正确性 |
| 单角色的权限范围 | T4 的角色/action 白名单、HTTP 403 和 Adapter 审计 |
| 单智能体拿到全部证据后的表现 | [同证据对照](validation_20261127/same_evidence_comparison/REPORT.md)中两个样本的最终诊断和审计评分 |

Python 工作流按能力分派任务并处理依赖。Agent 使用 Cerebrum 发送模型和工具请求，本地 AIOS Kernel 执行相应系统调用并实施取证权限检查。审计导出记录任务、调用、证据引用、会诊、校验与结论，评委可据此逐步复核。

## 4. 命令行复现

在仓库根目录运行。确保 8005 空闲，使用一份新的结果目录。合成场景的模型调用由独立只读 Kernel 承载，模型端点可换为当前机器的本地 Ollama 地址。

```bash
project=competition/aios-multiagent
gateway=$(ip route show default | awk 'NR==1 {print $3}')
commit=$(git rev-parse HEAD)
"$HOME/aios-minimal/.venv/bin/python" \
  "$project/validation_20261127/cross_scenario_df4da4e/run_cross_scenario.py" \
  --model-endpoint "http://${gateway}:11435" \
  --runtime-git-commit "$commit" \
  --pairs 5 \
  --dual-cause-pairs 10 \
  --output-dir "$HOME/consilium-cross-scenario-$(date +%Y%m%d-%H%M%S)"
```

如果仓库是 Windows Git 创建的工作树，在 PowerShell 中取 `git rev-parse HEAD` 的结果，然后将完整提交哈希传给 WSL 命令的 `--runtime-git-commit`。每个场景输出独立的 `benchmark-summary.json` 和逐轮记录。核对 `scenario_pass` 与 `meets_20_percent_threshold` 后再引用节省率。
