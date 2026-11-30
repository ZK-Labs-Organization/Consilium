# Consilium 参赛冻结与提交彩排

冻结标签为 `consilium-contest-20261130`。现场运行代码为 `2f84292f5e8c4de366fd32318aa7bd1f906f808a`，冻结提交在该代码之上归档 README 和彩排记录。麒麟来宾的 Java 制品 SHA-256 为 `fd48c0c964358d5f2c344a4030ef3b294d3d3ab940d9e9107e5b856d3e84b1ca`。Java 与 MariaDB 部署在 QEMU 银河麒麟 V11 LoongArch64，AIOS/Cerebrum 在 WSL2，Qwen2.5 7B 在 Windows Ollama。正式依赖与模型摘要见预检。

## 彩排验收

| 验收 | 本轮实跑结果 |
| --- | --- |
| 麒麟后端冷启动与普通账号 | 后端健康返回 UP，API 登录角色为 0，AIOS 明确关闭写操作 |
| 工作台三例 | 3/3。父路径故障定位实际阻断对象，健康目标无误归因，证据不足保留人工复核 |
| 浏览器查看与导出 | 证据 E3 可以跳转，三个下载文件与实时运行的 API 审计逐个一致 |
| 四角色固定任务图 | 四个独立角色进程、四项初始任务在首个完成前分派、三组双向问答及全部前置依赖通过 |
| 自动化检查 | Python 工具 9 项、集成 35 项、Linux Java 路径取证 1 项通过，工作台 JavaScript 语法通过 |

首次启动超过默认就绪等待时间，同一隔离实例完成初始化后才开始业务。第一轮工作台为 2/3。父路径证据已到达 AIOS，7B 把子文件写成致因对象，运行时按证据不足处理。修复仅适用于本次、单条、可验证的 ENOENT 或 ENOTDIR 观测。模型只复述同一路径、errno 和证据引用时，运行时可补全实际阻断父路径并标记 `validated_path_observation`。原始模型答复保留。冲突候选、待补查和无法证明的对象继续沿用复核规则。修复后重跑三例，并完成四角色任务图彩排。

[首轮工作台记录](workbench-first/contest-smoke-summary.json) · [修复后工作台记录](workbench/contest-smoke-summary.json) · [模型及环境预检](workbench/preflight.json) · [浏览器下载校验](workbench/browser-check.json) · [工作台截图](workbench/workbench-evidence.png) · [四角色轨迹检查](summary.json) · [隔离环境恢复记录](cleanup.json)

## 正式赛题证据与补充实验

- **正式并发结果。** 固定多 Agent 任务图沿用 `cf13469` 的麒麟现场六组配对，六组均完成，完整工作流中位降幅 **26.75%**，任务图 **27.25%**。本轮改动仅限自适应诊断的窄路径判断，固定任务图、工具、Kernel 和 Java 制品与计时版本相同。本轮实跑验证了固定任务图和导出，正式性能采用已归档的整批配对。截图底部保留界面标注的历史基准。 [现场性能报告](../adaptive/conclusion/RELEASE_REPORT.md)
- **复杂根因正确率。** 12 例新留出中，两种逐项复核在跨域双根因均命中 1/8，强单 Agent 为 0/8。最新公开子集按相同输入和评分器报告 Qwen2.5 7B 单模型 2/4 与 Qwen3-Coder 30B 单模型 4/4。后者作为补充对照，赛题正式验收沿用 7B/8B。 [角色对照](../adaptive/conclusion/ROLE_REPORT.md) · [30B 补充对照](../model-only-rca/QWEN3_CODER_REPORT.md)

现场链路开始前需确认来宾、模型与隔离后端已就绪。由仓库根目录运行工作台与协作检查，准备方式、日志位置、HTTPS 证书及用例清单见[现场复现协议](../adaptive/conclusion/RELEASE_PROTOCOL.md)。本轮用例单独归档在 [cases.json](workbench/cases.json)。
