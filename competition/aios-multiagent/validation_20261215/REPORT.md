# 2026-12-15 工作台后置证据校验

本轮在 Consilium 本地独立工作树实施，不修改 ThreshCore Vue 管理端，不推送远端。

## 同题项目借鉴

公开仓库最新提交已于本轮通过 GitLab API 核对，详见 peer-revisions.json。以下是阅读源码、报告和回执得到的设计借鉴，不代表复现了对方运行结果，也不作获奖排序。

| 项目 | 阅读范围与优点 | 本轮吸收 |
| --- | --- | --- |
| [StateTrail](https://gitlab.eduxiji.net/T2026104869913219/project3328599-426080) | coordination/sync_primitives.py、scheduler.py：命名空间权限、版本依赖、租约和状态追溯 | 校验输入摘要绑定本次观测与候选；校验事件进入同一时间线和导出 |
| [MVP](https://gitlab.eduxiji.net/T2026116539913346/project3328599-427057) | docs/06-ab-benchmark.md：同代码基线、固定变量、编译与测试验收 | 模型输出与独立证据验收分开；固定封存预测回放核对重构一致性 |
| [PerfHive](https://gitlab.eduxiji.net/T2026106119913373/project3328599-427088) | scheduler.py、7B 原始回执：区分调度机制与通用并行收益 | 单独记录校验新增模型调用为零，不把校验正确性包装成推理提速 |
| [SecOps-MAS](https://gitlab.eduxiji.net/T2026116539913957/project3328599-430020) | validation-series/summary.json：固定输入、独立门禁，保留 claimable=false | 拒绝结果和原因进入审计，不能只展示成功案例 |

## 实际实现

工作台真实自适应入口 AdaptiveRun.report 在模型汇总与跨角色复核之后统一执行确定性校验。校验只消费本轮 E3 的目标状态、当前 invocation stderr 路径证据和模型候选，不调用模型、不重新取证、不读取真值。不替模型补造未提出的根因。每一条已观测失败操作都需对应唯一支持的候选，额外无关候选、漏项、错误 errno、邻近路径、旧日志来源和不连续元数据会保留为待查。

生产 evidence_verifier.py 与离线 verify_operation_roots.py 复用 verify_one。离线仍要求从根开始的连续路径；现场 ENOENT/ENOTDIR 使用后端安全遍历后发布的策略范围内连续元数据。权限错误仍要求有效执行身份和完整路径；现场后端尚无相应有效身份及挂载观测，EACCES/EROFS 的现场闭环未完成。本轮不改 Java、不重跑 Maven，也不宣称覆盖这些现场错误类型。

工作台报告、公开 API 和审计下载包含原始入选候选、校验后对象、失败路径、证据链、状态、拒绝原因和输入 SHA-256。跨角色原始回执继续保留在审计中。校验通过表示当前观测支持候选原因，confirmed_root_cause 仍为 null，不等同于干预实验证明。

## 已完成的低成本验证

- Python 集成 44 项通过，包含新增 5 项发布边界用例。
- 共享校验原语 3 项通过。
- 复用封存新集的 16 份预测回放，6 份结论更新，与原封存校验结论逐份一致；新增模型调用 0。回放脚本 replay_archived_predictions.py，结果 replay-result.json。
- 工作台 JavaScript 语法检查通过。

## 现场与浏览器验收

取证与报告代码提交 c5886cab1e9ebd6fb10c84e7941d8743bd407399；麒麟 V11 / LoongArch64 后端、WSL2 AIOS、本地 qwen2.5:7b 指纹通过预检。三类工作台 API 冒烟全部通过，审计下载与 API 结果逐例一致：

| 场景 | 校验结果 | 模型 / 工具调用 | 本次运行耗时 |
| --- | --- | --- | --- |
| 双根因路径故障 | verified，两个致因对象，有完整已观测操作链 | 1 / 1 | 24.981 秒 |
| 健康 sshd | not_applicable，无根因误报 | 1 / 1 | 11.719 秒 |
| 服务失败但证据不足 | rejected，保留人工复核 | 2 / 2 | 11.299 秒 |

三例合计 4 次模型调用、4 次取证调用，后置校验新增模型调用 0。耗时仅作为本次冒烟回执，不作性能对照结论。原始公开快照、预检与汇总见 live-smoke/ 和 validation-summary.json。

Playwright 浏览器读取三份同一现场记录，确认已通过 / 待补证据 / 无需归因三种状态、原始候选展开、证据引用和校验时间线可见。发现原始模型说明与校验结果可能矛盾后，只调整页面呈现：主诊断卡和结论区以校验结果为准，原始模型说明放入可展开的记录。该显示调整复用现场记录验收，没有追加推理。浏览器无应用 JavaScript 错误；有既有 favicon.ico 404，不影响诊断。页面截图见 [工作台校验结果](workbench-evidence-verified.png)。

## 复用与后续门槛

没有运行全量模型实验、性能批次、Java 全量回归或原始模型预测重采集。后续只改显示或校验逻辑时，优先运行本目录的封存预测回放和受影响的检查；输入、模型、提示词、取证方式或评分规则变化时，才评估是否需要新的推理批次。同一输入与代码版本已有成功回执时直接引用，失败只重跑定位到的受影响步骤。回放命令在仓库根目录运行：

```bash
/home/dministrator/aios-minimal/.venv/bin/python competition/aios-multiagent/validation_20261215/replay_archived_predictions.py /tmp/consilium-root-replay.json
```

冲一等奖仍需补齐：现场 EROFS 挂载观测与执行身份链；独立双根因测试集的未覆盖组合；在冻结输入、模型、预算和评分规则下完成最终对照。当前工作解决真实入口闭环与展示可信度，不足以证明已经达到一等奖水平。
