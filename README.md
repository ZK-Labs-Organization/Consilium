# Consilium

**面向 Linux 主机故障诊断的 AIOS 多智能体协作系统**

Consilium 将复杂运维问题拆分为磁盘、日志、服务和安全策略四类子任务，由多个专业智能体并行取证、交叉复核，再生成可追溯的诊断报告。

## 赛题对应

- **赛题：** 智能体操作系统中的多智能体协作技术
- **赛道：** 2026 年全国大学生计算机系统能力大赛·操作系统设计赛·中西部与华南区域赛·功能挑战赛道
- **团队：** 走到哪算哪 · 陕西机电职业技术学院
- **成员：** 赵文凯、张恩予、刘孜璇

## 四个智能体怎么协作

| 角色 | 负责的证据 | 一起复核的角色 |
| --- | --- | --- |
| DiskAgent | 磁盘容量、挂载点 | LogAgent |
| LogAgent | 日志事件、错误码和时间窗口 | DiskAgent、ServiceAgent |
| ServiceAgent | systemd 状态和服务配置 | LogAgent、SafetyAgent |
| SafetyAgent | 只读权限和审批边界 | ServiceAgent |

每个角色在独立 OS 进程里保存自己的消息、任务状态和调用记录。三组复核交换问题与回复，汇总器将结论关联到原始证据。证据存在冲突或覆盖不足时，报告会保留待人工复核的项。

```mermaid
flowchart LR
    A[主机故障] --> B[Python 任务协调器]
    B --> C[四个角色进程]
    C --> D[三组双向复核]
    D --> E[诊断报告与审计]
    C --> F[AIOS Agent Factory]
    F --> G[AIOS Kernel]
    G --> H[Ollama]
    G --> I[Linux ThreshCore 只读取证]
```

Consilium 的 Python 协调器负责业务依赖。角色通过 AIOS 的 Agent Factory 接口提交模型和工具工作项，项目适配的进程池执行工作项，AIOS Kernel 调度模型与工具调用。工具权限由 Kernel 根据角色检查。

## 验证结果

复验绑定到 Consilium 提交 `f0cb36c`、Ubuntu 22.04 WSL2 和同一份 Qwen2.5 7B 模型。源码指纹、模型摘要、评测器和原始记录都在验收报告中。

| 验证 | 结果 |
| --- | --- |
| 串行与四路并发 | 七个固定场景共 30 组配对，两种方式各 30/30 通过完整评分。双根因场景的配对中位耗时下降 36.84%。 |
| 留出样本 | 一个服务权限场景做了五组配对，串行和并发各 5/5 通过。 |
| 真实后端 | 四个角色进程完成四项 Linux 取证、三组双向复核和七次通过校验的模型输出。 |
| RootCauseBench | 四例完成，根因提交命中 1/4，首故障服务命中 3/4。 |

## 部署和运行

### 命令行复现

1. 按[环境清单](competition/aios-multiagent/ENV_CHECKLIST.md)准备 WSL2、AIOS、Ollama 和 Linux ThreshCore 后端。
2. 在仓库根目录运行 `bash competition/aios-multiagent/scripts/repro.sh --preflight` 检查环境。启动和演示步骤见[运行说明](competition/aios-multiagent/README.md)与[工作台手册](competition/aios-multiagent/DEMO_RUNBOOK.md)。
3. 使用隔离后端的普通测试账号并配置凭据后，在同一终端运行 `bash competition/aios-multiagent/scripts/repro.sh run`，获取本次工作流与审计记录。

### 网页工作台

网页工作台展示四路取证、任务依赖、双向复核和审计记录，并支持导出本轮结果。按手册启动 Kernel 和工作台后，浏览器打开 `http://127.0.0.1:8766/`。[工作台启动步骤](competition/aios-multiagent/DEMO_RUNBOOK.md)

## 仓库与资料

- `competition/aios-multiagent/integration/` 存放角色进程、协作工作流、AIOS 适配与网页工作台。
- `competition/aios-multiagent/tools/` 存放场景回放、配对基准和评分器。
- 查看[同版本复验报告](competition/aios-multiagent/validation_20261128/candidate-f0cb36c/REPORT.md)、[AIOS 接入说明](competition/aios-multiagent/integration/AIOS_NATIVE_AGENT_FACTORY.md)、[公开集口径](competition/aios-multiagent/PUBLIC_DATASETS.md)或[技术说明与历史实验](competition/aios-multiagent/README_technical_2026-11-27.md)。

## 许可

源代码采用 [Apache-2.0](LICENSE)，文档采用 [CC BY-SA 4.0](LICENSE-docs.md)。第三方组件见 [NOTICE](NOTICE)。
