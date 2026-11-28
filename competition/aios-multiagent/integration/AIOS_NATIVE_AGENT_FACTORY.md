# AIOS 原生 Agent Factory 接入

## 当前调用路径

```text
Python DAG 协调器
  └─ 专家 Agent 常驻进程（每个角色一个）
       └─ Cerebrum LLMQuery / read-only ToolQuery → AIOS /agents/submit
            └─ AIOS Agent Factory ProcessPoolExecutor 子进程
                 └─ AIOS /query → 内核 LLM syscall 队列 → 本地模型
```

四类专家 Agent 的 inbox、working memory、任务历史和调用审计保存在各自的角色进程中。角色进程将模型与只读工具操作提交给 AIOS 的 Agent Factory 接口；本地 Factory 注册表只接受 `consilium/disk`、`consilium/log`、`consilium/service`、`consilium/safety` 四个名称，并在独立 OS worker 中创建短生命周期的查询 Agent。模型和工具请求随后进入 AIOS Kernel 对应的 syscall 队列，并由角色 ACL 检查。

AIOS 上游版本的默认 Agent Factory 使用进程内线程池。`kernel.py` 在加载上游 `runtime.launch` 前替换该 Factory hook，并以本地 allowlist 和进程池执行任务，同时保留 `/agents/submit`、`/agents/{id}/status` 接口合同。任务正文经 Kernel 内存中的一次性随机令牌转交给进程池；Factory 状态文件只保存令牌占位符和结果，不记录完整证据提示。没有修改 AIOS 上游 checkout；所有适配位于本比赛目录。

## 调度边界

AIOS Agent Factory 负责接受并调度 Agent 工作项，AIOS 内核调度模型和工具 syscall。专家任务之间的业务依赖 DAG 目前仍由 Python 协调器管理：依赖满足后再提交相应模型工作项。不能将业务 DAG 表述成 AIOS 上游原生 DAG 调度器。

## 当前联调记录

2026-11-27 在 Ubuntu 22.04 WSL2 对当前工作树完成真实 AIOS + Linux ThreshCore 联调，记录位于 `validation_20261127/phase2_live_integration/run-20261127-163134-97e74f/`：

- 4 个角色进程 PID 分别为 25661、25662、25663、25664；AIOS Factory execution ID 与 worker PID 记录在工作流 JSON 中；
- 4 个实际后端取证任务通过 AIOS Tool syscall 完成，Kernel 记录 13 条工具事件和 8 条角色 ACL 事件；
- 7 次 AIOS LLM 请求的输出均通过事实和结构校验；
- 3 对 Agent 完成 6 条请求/回复消息，任务 DAG 全部成功；
- 进程池状态、只读开关、模型端点和后端数据库身份写入环境清单。

该轮工作流记录为 `workflow/live-workflow-20261127-163150-646064.json`。环境清单的源码哈希已与候选版工作树核对。下一轮验收覆盖同版本串并行基准和原生 Linux 或麒麟环境。

为避免多个验证 Kernel 共用上游 `proc/` 目录，适配器把 AIOS execution 状态写到本次 `AIOS_RUN_DIR/aios-processes/`，每次运行分别保存。新运行数据不得覆盖历史基准目录。
