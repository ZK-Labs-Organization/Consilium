# Consilium 跨环境验证证据

WSL2 在 Windows 管理的虚拟机内运行 Linux 内核，可以提供标注发行版和架构的 Linux 实验结果。[Microsoft WSL 版本对照](https://learn.microsoft.com/en-us/windows/wsl/compare-versions)

两套记录共同覆盖 **Linux 上的 AIOS 协作与可复现实验**，以及 **银河麒麟 V11 LoongArch64 后端的实际跨环境取证**。不同提交、样本和计时方式保留各自的数字。

| 要证明的能力 | 环境与版本 | 实测结果 | 原始证据 |
| --- | --- | --- | --- |
| 固定输入下的完整流程与并发收益 | Ubuntu 22.04 WSL2 x86_64，`f0cb36c` | 7 个固定场景共 30 组配对；两种模式各 30/30 完整通过。双根因配对耗时中位下降 36.84%。 | [同版本复验](../validation_20261128/candidate-f0cb36c/REPORT.md) |
| 规则范围内的冻结留出与配对复验 | Ubuntu 22.04 WSL2 x86_64，`cafdb77` | 12 例冻结合成留出完整通过 12/12。该提交另做双根因固定输入 5 组配对，配对耗时中位下降 35.81%。 | [留出及配对原始记录](run-cafdb77-01/REPORT.md) |
| 两处 Linux 后端的真实取证 | WSL2 上的真实 ThreshCore 后端，`f0cb36c`。QEMU 银河麒麟 V11 LoongArch64 来宾运行 Java 和 MariaDB，WSL2 仍运行 AIOS，Windows 运行 Ollama，`ce9f3d0`。 | 两批均完成四类只读取证、三组双向复核和审计导出。麒麟确认了目标发行版、架构、工具权限与校验。 | [WSL2 实跑](../validation_20261128/candidate-f0cb36c/REPORT.md#真实后端与公开集) · [麒麟实跑](kylin-live/REPORT.md#四角色真实取证验收) |
| 麒麟链路现场耗时 | QEMU 麒麟后端、WSL2 AIOS、Windows Ollama，`348e9ba` | 3 组现场配对均通过，降幅中位 16.54%。每轮重新采集，观察值会变化。 | [现场配对](kylin-live/REPORT.md#现场串并行探索性对照) |
| 麒麟现场 20% 门槛 | 同一套 QEMU 麒麟、WSL2 AIOS、Windows Ollama，`e18f332` | 优化 AIOS 队列调度后，六组正式配对全部通过。完整工作流降幅中位 **23.27%**，DAG 降幅中位 **23.94%**。 | [复验与原始记录](kylin-live/FOLLOWUP.md#麒麟现场性能) |
| 模型独立根因能力 | Windows 宿主的同一模型，公开样本与麒麟现场故障分别评分 | 公开提交级根因命中 2/4。麒麟现场权限故障命中 0/1，另有一个健康对照正确、无误报。 | [公开样本](model-only-rca/REPORT.md) · [麒麟受控故障](kylin-live/REPORT.md#单模型独立诊断) |
| 麒麟同证据诊断对照 | QEMU 麒麟受控 systemd，Windows Ollama，`e30c189` | 8 个故障和 2 个健康对照。严格故障命中为单模型 **3/8**、四角色独立 **1/8**、四角色加复核 **0/8**、同调用数通才 **1/8**。 | [任务对照与错例](kylin-live/FOLLOWUP.md#同证据任务对照与独立根因) |

## 赛题及答辩口径

可以表述为「我们先在 Ubuntu WSL2 冻结输入，复验 AIOS 四角色协作和串并行耗时，再把同一架构接到 QEMU 麒麟 LoongArch64 的真实取证后端，完成四路取证、三组双向复核和审计导出。」

WSL2 固定输入的 36.84%、麒麟现场首轮的 16.54% 和调度复验的 23.27% 各自对应表内的版本与计时边界。现有证据支持麒麟来宾中后端和数据库已运行，也支持三处组件能协同工作。AIOS 尚未在麒麟来宾本机验收，实体 LoongArch 设备也需要独立证据。若需比较两个环境中的性能差异，可统一代码、模型配置、输入快照、评分器和计时边界，再报告各环境的原始配对结果。
