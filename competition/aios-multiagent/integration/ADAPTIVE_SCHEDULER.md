# Consilium 自适应调度

现场工作台的「Linux 自适应诊断」以及 CLI `integration/adaptive_workflow.py` 使用同一个调度器。固定场景、历史回放和原有基准入口继续使用各自的固定任务图。

| 策略 | 实际执行 |
| --- | --- |
| L1 单模型、单 Agent | 主诊断 Agent 读取一个范围的证据，由 Qwen2.5 7B 给出初判。 |
| L2 单模型、多 Agent | 协调器把需要多种证据的任务按能力派发给对应的磁盘、日志、服务或安全 Agent。专员回传只读证据，主诊断使用 Qwen 汇总。 |
| L3 双模型、单 Agent | 单一范围还需要复核时，主诊断 Agent 通过 AIOS 调用 Llama 复核，再由 Qwen 定稿。 |
| L4 双模型、多 Agent | 跨域取证且需要第二模型复核。复核提出的新证据需求由协调器交给有相应权限的专员，取证完成后再定稿。 |

调度器根据请求的取证范围做第一次选择。失败服务会触发日志取证，日志异常且没有服务证据会触发服务查询。初判或复核可从同一只读工具目录提出补查。高挂载占用与服务失败并存、日志异常但目标服务未失败、模型报冲突或证据不足，以及显式升高的风险，都可能触发第二模型检查。具体服务状态只允许请求中指定的字面 `.service` 名称，或从失败列表得到的唯一服务。日志读取使用运维配置的路径和有限行数。

第二模型只有在配置生效、模型已安装，且完整驻留合适的 GPU 或测得足够的显存余量时才可调度。遥测未知、模型失败或预算不足时，审计写入原因，结论保留人工复核。默认预算为最多 5 次模型调用、1,920 个生成 token 的分配额度、8 次工具调度、2 批追加取证，120 秒后停止接纳新工作。已开始的调用使用原有请求超时。所有执行链继续通过 AIOS Native Agent Factory、Cerebrum 和只读 ThreshCore 适配器。

```mermaid
flowchart TD
    A["读取任务范围、风险和预算"] --> B{"需要跨域取证？"}
    B -->|否| C["L1 主诊断读取证据"]
    B -->|是| D["L2 专员并行取证"]
    C --> E["Qwen 初判与证据检查"]
    D --> E
    E --> F{"仍需复核且模型资源可用？"}
    E -->|发现新取证依赖| B
    F -->|是，单 Agent| G["L3 Llama 复核"]
    F -->|是，多个 Agent| H["L4 Llama 复核"]
    G --> I{"复核要求追加证据？"}
    H --> I
    I -->|是| B
    I -->|否| J["Qwen 定稿与审计"]
    F -->|否| K["生成报告或标记人工复核"]
```

## 启用双模型

让 AIOS 可以访问本机隔离 Ollama 的 11436 端口，其中预装 `qwen2.5:7b` 和 `llama3.1:8b`。Windows 宿主与 WSL2 分开时使用专用虚拟网卡转发。Kernel 启动环境增加以下设置。独立 Ollama 的双模型驻留可使用 `OLLAMA_MAX_LOADED_MODELS=2`。

```bash
export AIOS_OLLAMA_HOST_OVERRIDE="http://${gateway}:11436"
export AIOS_CONSILIUM_SECONDARY_MODEL=llama3.1:8b
```

`gateway` 取 Windows 的 WSL 虚拟网卡地址。在模型与 Kernel 同一环境下，也可使用 `http://127.0.0.1:11436`。使用原单模型隔离端口时，现场调度仍可执行 L1、L2。

## 启动请求

工作台提供服务巡检和跨域取证两个起点。API 可以另外指定目标、风险和预算，例如向 `POST /api/runs` 提交以下 JSON。

```json
{
  "scenario_id": "live",
  "diagnosis": {
    "target_unit": "nginx.service",
    "domains": ["service", "log"],
    "risk": "elevated",
    "model_calls": 5,
    "output_tokens": 1920,
    "tool_calls": 8,
    "time_seconds": 120
  }
}
```

CLI 的请求文件写 `diagnosis` 对象本身。

```bash
python competition/aios-multiagent/integration/adaptive_workflow.py \
  --kernel http://127.0.0.1:8007 --request diagnosis.json --output run.json
```

审计的 `strategy.history` 记录模式和变化原因，时间线记录 `STRATEGY`、`RESOURCE_DECISION` 和 `MODEL_ROUTE`。高风险、复核不足和未解决的证据请求保留 `needs_human_review`。现场输出可给出模型分析，确认根因与写操作权限继续由证据和审批边界保护。

## 读取诊断结论

CLI、工作台和审计的 `final` 提供以下字段。

| 字段 | 含义 |
| --- | --- |
| `observed_target` | 工具观测到的目标单元、状态和证据 ID。缺少可信状态时为 `unknown`。 |
| `cause_status` | `supported` 表示当前证据支持候选原因，`unresolved` 表示原因待查，`not_applicable` 表示本轮观测未记录目标故障。 |
| `root_candidates` | 模型提出的绝对路径、可选数值 errno 及每项证据引用。候选可以随复核变化。 |
| `needs_human_review` | 读者仍需复核的标记，包括失败原因未明、补查未完成或风险升级。 |

工作流完成状态用于表示流程可返回报告。服务失败或原因待查仍可形成有效报告。写授权和根因人工确认继续由报告外的受控流程处理。

[功能验证和审计记录](../validation_20261129/adaptive/REPORT.md)


## 只读时限与独立复核调度

集成 Kernel 的普通账号只读查询默认 HTTP 时限为 40 秒，状态接口公布 backend_timeout_seconds。显式 THRESHCORE_TIMEOUT_SECONDS 优先，仍限制在 1–120 秒。独立 adapter 客户端的通用默认值维持 15 秒。

AIOS_OVERLAP_INITIAL_REVIEW 默认为 auto；0 关闭，1 与 auto 均受相同条件约束：四域、四工作者、低风险、完整双路径 ENOENT/ENOTDIR 证据、无冲突或待取证项、足够预留复核预算。每份复核仍校对原始证据摘要；追加观测导致摘要变化时舍弃旧复核，预算允许才重新请求。

任一已请求的初始观测缺失时，工作流保留其他观测及此前预算限制，直接返回失败和人工复核，不对缺失的证据继续花费模型调用。Linux 后端固定 df -h 查询的进程时限单独设为 20 秒，超时仍只执行一次。没有增加自动整轮重试。


AIOS_INTEGRATION_LLM_WORKERS 默认为 1。选用 auto 时，仅在显式配置隔离 Ollama 路由且关闭上下文管理器时使用 4 个独立队列工作者，其他情况使用 1 个。1 显式选择原分组 FIFO；4 显式请求独立工作者，条件不满足时拒绝启动。该设置不会增加工作流的模型调用或输出预算。

启用 AIOS_PIPELINE_TARGET_REVIEW=1 且模型队列配置 4 个独立工作者后，四域、四工作者、低风险且预算充足的指定目标请求可试用流水调度。四项取证同时提交。目标服务有两条调用级结构化路径故障时，每组复核等自己的证据齐全后即可启动，汇总仍依赖全部初始观测。提前发出的复核会占用已有预算，即使后来另一个观测失败。没有满足双故障证据条件时，复核回到常规流程。

低风险、目标服务明确且同一批次同时取证服务和磁盘时，可启用 AIOS_PRIORITIZE_SERVICE_OBSERVATION=1。日志和策略照常并行，磁盘查询在目标服务查询返回后启动。服务查询失败也会释放磁盘取证，缺证据时仍按原规则保留人工复核。单工作者路径维持原顺序。此选项适用于已经观察到同一后端的磁盘和服务命令互相拖慢的环境。
