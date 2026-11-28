# Consilium

**面向 Linux 主机故障诊断的 AIOS 多智能体协作系统**

Consilium 将复杂运维问题拆分为磁盘、日志、服务和安全策略四类子任务，由多个专业智能体并行取证、交叉复核，再生成可追溯的诊断报告。

## 赛题对应

- **赛题：** 智能体操作系统中的多智能体协作技术
- **赛道：** 2026 年全国大学生计算机系统能力大赛·操作系统设计赛·中西部与华南区域赛·功能挑战赛道
- **团队：** 走到哪算哪 · 陕西机电职业技术学院
- **成员：** 赵文凯、张恩予、刘孜璇

## 协作流程

1. 调度器按能力分派磁盘、日志、服务和安全策略四项取证任务。四类 Agent 在独立进程中并行执行。
2. 磁盘与日志、日志与服务、服务与安全三组 Agent 分别交换问题和回复。依赖满足后生成诊断报告，保留证据引用和协作审计。
3. 项目通过 AIOS Agent Factory 接口提交模型与工具工作项，由适配后的进程池执行，AIOS Kernel 调度模型与只读工具调用。业务任务依赖由项目协调器管理。

## 验证结果

| 验证 | 结果 |
| --- | --- |
| 候选版真实后端联调 | Ubuntu 22.04 WSL2、Qwen2.5 7B。四个角色进程、四项 Linux 工具取证、七次模型输出校验和三组双向复核通过。 |
| 候选版公开集补充验证 | RootCauseBench 四例全部完成，根因提交命中 1/4，首故障服务命中 3/4。 |
| 改造前自建集基准 | 七个场景共 26 组串并行配对，两种方式各 26/26 通过完整评分。双根因场景 10 组配对中位耗时减少 36.56%。 |

候选版的串并行性能和原生 Linux、麒麟环境待复测。

## 运行与证据

- [环境与复现入口](competition/aios-multiagent/README.md)
- [工作台演示手册](competition/aios-multiagent/DEMO_RUNBOOK.md)
- [AIOS 联调记录](competition/aios-multiagent/integration/AIOS_NATIVE_AGENT_FACTORY.md) · [公开集评测](competition/aios-multiagent/PUBLIC_DATASETS.md) · [自建集复验](competition/aios-multiagent/validation_20261127/disk_log_review_followup/REPORT.md)
- [技术说明与历史实验索引](docs/competition/README_technical_2026-11.md)

## 许可

源代码采用 [Apache-2.0](LICENSE)，文档采用 [CC BY-SA 4.0](LICENSE-docs.md)。第三方组件见 [NOTICE](NOTICE)。
