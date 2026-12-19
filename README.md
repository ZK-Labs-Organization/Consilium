# Consilium

**基于 AIOS 的 Linux 只读协作诊断工作台**

Consilium 把一次 Linux 故障排查分给磁盘、日志、服务和安全四类 Agent。四项取证按依赖调度，三组跨角色问答复核后给出诊断。工作台能从根因回查失败操作、实际阻断路径和证据引用，并导出完整运行审计。

参赛界面是 **Consilium 工作台**。ThreshCore Java 后端为它提供 Linux 只读取证 API。Consilium 协调器管理业务任务图，Cerebrum SDK 和 AIOS Kernel 承载模型、工具请求及角色访问控制。

[启动工作台](competition/aios-multiagent/DEMO_RUNBOOK.md#工作台进程未启动时) · [演示路线](competition/aios-multiagent/DEMO_RUNBOOK.md#2-工作台演示顺序) · [赛题证据索引](competition/aios-multiagent/EVIDENCE_INDEX.md)

## 运行

- **查看工作台审计。** 按演示手册启动本地服务后打开 [Consilium 工作台](http://127.0.0.1:8766/)。可查看内置历史记录、运行 Linux 自适应诊断或选择固定双根因演练。现场入口需要隔离 Linux 后端和普通测试账号。[启动与环境说明](competition/aios-multiagent/DEMO_RUNBOOK.md)
- **命令行复现固定案例。** 从仓库根目录在 Linux 或 WSL2 执行。准备 Python 3.10、Git、curl、iproute2 和本地 `qwen2.5:7b`。确保隔离模型端点可达，输出目录尚未创建。[依赖和端口](competition/aios-multiagent/ENV_CHECKLIST.md)

```bash
export AIOS_REPRO_EVIDENCE_ROOT="$PWD/../consilium-replay-01"
bash competition/aios-multiagent/scripts/repro.sh --fixture
```

固定案例结束后查看输出目录的 `workflow/report.json`。麒麟现场的部署、预检和计时命令见[竞赛复验手册](competition/aios-multiagent/COMPETITION_EVALUATION.md)。

## 已验证结果

| 验收项 | 结果 |
| --- | --- |
| 四角色协作 | 现场两类双根因配对，两侧每次都完成四项取证、四次模型调用和三组有效复核。 |
| 现场根因校验 | 缺失＋非目录、缺失＋权限拒绝两类样本均证实双根因。权限取证包含调用级实际执行身份和连续路径。 |
| 两个四槽现场样本 | 缺失＋非目录 **22.20 → 15.28 秒（31.18%）**；缺失＋权限拒绝 **22.38 → 21.37 秒（4.49%）**。每类各一对，前者达到 20%，后者未达到。 |
| 独立冻结留出 | 最终报告 **13/16** 严格通过，双根因 **6/8**。 |

现场结论发布前使用确定性校验，只有模型候选与本次证据一致时才发布根因。证据不足时保留待查。现场 EROFS 的只读挂载证据仍待接入。两组四槽配对的适用范围、历史实采和固定演练数据见[证据索引](competition/aios-multiagent/EVIDENCE_INDEX.md)。

独立权限样本另用默认并行取证复验一对，取消服务优先等待后节时 39.35%，双根因和三组复核均通过。[复验与归档](competition/aios-multiagent/validation_20261216/REPORT.md#权限样本取消服务优先等待的配对)

## 系统与源码

工作台按目标、风险和证据需求分派角色，必要时使用第二模型复核。固定四角色任务图承担赛题验证，保留任务依赖、三组问答和调用回执供核对。[自适应策略](competition/aios-multiagent/integration/ADAPTIVE_SCHEDULER.md) · [Agent Factory 与 Kernel 分工](competition/aios-multiagent/integration/AIOS_NATIVE_AGENT_FACTORY.md)

| 路径 | 内容 |
| --- | --- |
| [web](competition/aios-multiagent/web/) | Consilium 参赛工作台 |
| [integration](competition/aios-multiagent/integration/) · [adapter](competition/aios-multiagent/adapter/) | 工作流、工作台 API、AIOS 接入和只读取证适配器 |
| [scripts](competition/aios-multiagent/scripts/) · [fixtures_v2](competition/aios-multiagent/fixtures_v2/) | 启动复现与固定案例 |
| [src](src/) | Linux 取证后端及测试 |

2026 年全国大学生计算机系统能力大赛 · 操作系统设计赛 · 中西部与华南区域赛功能挑战赛道 · proj4。陕西机电职业技术学院「走到哪算哪」队，赵文凯、张恩予、刘孜璇。

代码采用 [Apache-2.0](LICENSE)，文档采用 [CC BY-SA 4.0](LICENSE-docs.md)。[第三方说明](NOTICE) · [贡献说明](CONTRIBUTING.md)
