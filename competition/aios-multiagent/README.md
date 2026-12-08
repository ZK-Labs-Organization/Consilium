# Consilium｜AIOS 多智能体协作

Consilium 面向 Linux 主机运维诊断，将复杂事件拆分为磁盘、日志、服务状态和安全策略任务。四类专业 Agent 并行收集证据，通过三组双向复核检查结论边界，并生成包含证据引用与审计轨迹的诊断结果。

## 赛题实现

- 四类角色覆盖不同工具权限和证据范围，任务按照依赖关系执行。
- 四个有状态角色 Agent 各运行在独立 OS 进程；模型和工具工作项经 AIOS Agent Factory `/agents/submit` 进入隔离 worker，再由 Kernel 调度 syscall。
- AIOS Kernel 承载模型与只读工具 syscall；使用本地 `qwen2.5:7b`。
- Linux ThreshCore 后端提供磁盘、日志、systemd 和策略证据。
- 证据不足或相互矛盾时保留不确定性；诊断流程不执行写操作。
- 业务依赖 DAG 由 Python 协调器管理；AIOS 原生调度目前落在 Agent Factory 工作项和 Kernel syscall 层。

## 当前复验

[2026-12-09 整体回归](validation_20261209/REPORT.md)记录当前本地源码的 Maven verify、54 项 Python 测试、工作台语法和麒麟三类现场冒烟。

Ubuntu 22.04 WSL2 上的受测提交为 `f0cb36c`。串行、四路并发、真实后端联调和公开集使用同一份 Qwen2.5 7B 模型和 AIOS 源码快照。

- 七个固定场景共 30 组配对，串行和并发均 30/30 通过完整评分。历史权限场景重复 5 次，两种方式均 5/5 通过。
- 真实后端完成四项只读取证、三组双向复核和七次通过校验的模型输出。
- RootCauseBench 四例完成，根因提交命中 1/4，首故障服务命中 3/4。事后复算取检索首项，提交命中 3/4。

固定场景的完整流程通过数包含代码预计算、受约束复核和确定性汇总。真实后端工作流验证取证与审计，模型报告保留根因未确认。11 月 29 日的 12 例冻结合成留出覆盖同一套规则和标签，完整流程通过 12/12。

- [2026-12-08 新案例消融、三框架对照与现场验收](validation_20261208/REPORT.md)，含只读目录合并、同批调度和新案例双根因校验。
- [验证口径与复算](validation_20261129/metric-audit/README.md)
- [冻结留出与协作对照](validation_20261129/run-cafdb77-01/REPORT.md)
- [同版本复验报告](validation_20261128/candidate-f0cb36c/REPORT.md)
- [真实后端 ENOSPC 故障注入](validation_20261125/phase2_live_integration/答辩演示证据记录_2026-11-25.md)
- [本地演示工作台说明](DEMO_RUNBOOK.md)
- [AIOS Agent Factory 接入和验收边界](integration/AIOS_NATIVE_AGENT_FACTORY.md)
- [公开数据集子集与评测边界](PUBLIC_DATASETS.md)

## 运行

查看[环境清单](ENV_CHECKLIST.md)，配置 AIOS、Ollama、本地后端和隔离测试凭证后，在 WSL 项目根目录运行：

```bash
bash competition/aios-multiagent/scripts/repro.sh --preflight
bash competition/aios-multiagent/scripts/repro.sh run
```

执行当前 Factory/进程隔离联调，并附加四例公开集验证：

```bash
python competition/aios-multiagent/integration/run_phase2_live.py \
  --kernel-port 8005 --include-public-dataset
```

完整协作流程在 Ubuntu 22.04 WSL2 上验证，并已接通 QEMU LoongArch64 银河麒麟 V11 的真实 Java 后端。[麒麟验证记录](validation_20261129/kylin-live/REPORT.md)覆盖真实四路取证与审计，AIOS 和模型分别运行在 WSL2 与 Windows。最新六组现场配对全部通过，完整工作流配对耗时降幅中位数为 **23.27%**。[现场复验与同证据诊断对照](validation_20261129/kylin-live/FOLLOWUP.md)。完整技术说明、历史记录和证据索引见[技术版 README](README_technical_2026-11-27.md)。
