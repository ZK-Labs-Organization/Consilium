# Consilium 参赛候选版验收报告

2026 年 11 月 30 日，受测代码为 `cf13469f820845cc8b26a39ca6922f35e3d265d6`。Java 制品 SHA-256 为 `fd48c0c964358d5f2c344a4030ef3b294d3d3ab940d9e9107e5b856d3e84b1ca`。取证后端和 systemd 运行于 QEMU 银河麒麟 V11 LoongArch64，AIOS/Cerebrum 运行于 WSL2，本地 Ollama 运行于 Windows。工作台与串并行采用 Qwen2.5 7B，模型摘要、并行槽和预检信息随运行归档。

## 麒麟 HTTP 工作台

| 用例 | 验收结果 |
| --- | --- |
| 子文件访问因父路径类型错误失败 | 确认失败操作 `blocker/target.conf`，定位实际阻断对象 `blocker`，可跳转至证据 E3 |
| 健康目标旁存在失败单元 | 目标为运行中，未将邻近故障归因给目标 |
| 失败单元证据不足 | 记录失败状态，保留未解决和人工复核 |

三个用例均由普通账号经 HTTPS 实时取证，并从工作台接口导出相同审计。第一轮只有 2/3 通过，父路径故障只复述了报错文件。候选版用本次 systemd 调用绑定的 stderr 补齐证据；当只有一个可确定的阻断路径、模型未产出候选且证据充分时，运行时校验并填充结论，审计注明 `validated_path_observation`。留出评测单独计量模型诊断。 [三例验收](release-live-04/contest-smoke-summary.json) · [正例审计](release-live-04/parent_path.json) · [普通账号 HTTP 探针](release-live-04/http-probe.json) · [工作台截图](release-live-04/parent-path-workbench.png) · [首轮记录](release-live-02/contest-smoke-summary.json)

## 麒麟现场串并行

一组预热后完成六组正式配对。每轮重新从麒麟后端取证，串行和并发使用同一代码、制品、模型、环境、评测器和重试规则，交替执行顺序。完整工作流**逐对降幅中位数为 26.75%**，任务图为 **27.25%**。六组完整工作流降幅依次为 **29.24%、25.72%、27.77%、−0.65%、29.76%、21.97%**。首轮有一组并发复核收到模型服务 HTTP 502，完整性门槛未通过；补入有上限的瞬态重试后重跑了整批，首轮及预热均随档保留。 [最终配对](release-timing-02/pairs/summary.json) · [完整原始记录](release-timing-02/runs.zip) · [模型与制品](release-timing-02/runtime.json) · [首轮配对](release-timing/pairs/summary.json) · [首轮原始记录](release-timing/runs.zip)

12 条正式运行的审计验证了四个独立角色进程、四个自动分派的根任务、三组问答消息以及所有前置依赖。并发组的六次执行的调度轨迹均显示四个根任务在首个结果返回前已分派。四个根任务分别取磁盘、日志、服务和权限证据；复核连接磁盘↔日志、日志↔服务、服务↔权限，汇总等待复核完成。 [协作审计](release-timing-02/collaboration-audit.json)

## 20 例冻结留出

这 20 例由麒麟来宾实采并预先冻结，含 14 例可诊断故障、4 例健康、2 例证据不足。真值同时保留受控故障及逐项解除的记录。两个方法使用同一观测池、模型标识、预算、输出契约与结果评分器，逐例调整执行顺序。动态组实际选择 L1 四次、L2 十六次。此轮耗时包含 AIOS、实采证据回放和本地模型推理。

| 指标 | 动态调度 | 强单 Agent |
| --- | ---: | ---: |
| 严格通过 | 9/20 | 9/20 |
| 可诊断故障严格通过 | 5/14 | 7/14 |
| 双根因严格通过 | 0/6 | 1/6 |
| 路径与只读挂载双根因严格通过 | 0/4 | 1/4 |
| 健康误报 | 0/4 | 2/4 |
| 证据不足时保留未解决和人工复核 | 2/2 | 2/2 |
| 故障答对且模型原答完整引用 | 3/14 | 2/14 |
| 故障答对且校验后证据链完整 | 5/14 | 7/14 |
| 工具调用 / 模型调用 | 40 / 20 | 80 / 22 |
| 端到端中位耗时 | 3.99 秒 | 3.48 秒 |

两组均在证据不足场景留下了推测性的候选，因此严格评分均为 0/2。两组均无错误诊断被标为证据支持。跨域错例显示，动态组会将只读挂载内的报错文件写为致因对象，校验器因此保留未解决。动态组在本批观测中减少了健康误报和取证调用，但未显示开放式根因准确率优势。 [冻结清单](release-holdout/manifest.json) · [干预记录](release-holdout/interventions.json) · [逐例评分](release-final-results/comparison/score.json) · [模型请求与响应](release-final-results/comparison/requests-responses.zip) · [评测审计](release-final-results/comparison/audit.json) · [前一候选独立运行](release-results/comparison/score.json)

## 赛题对应

| 公开题面要求 | 本版证据 |
| --- | --- |
| 使用 AIOS SDK，实现不少于四类 Agent、四个可并行子任务和自动分派 | 十二条现场轨迹与 AIOS 状态，六次并行均验证四个根任务重叠 |
| 不少于三对跨角色双向交互，满足先后依赖 | 按问题 ID 与回复 ID 逐一复核，检查依赖完成事件先于后续节点启动 |
| 现场并发相比多 Agent 串行耗时减少至少 20% | 本次六组全部完成，完整工作流配对中位降幅 26.75% |
| 复杂任务正确完成，解释分工是否有必要 | 固定流程通过，工作台三例通过；开放留出分开报告，双根因与协作相对优势仍是待补证据 |

公开题面要求 Linux、AIOS 和端侧 7B/8B。本版本的可复现部署跨麒麟、WSL2 和 Windows，尚未验收 AIOS、后端与本地推理同机麒麟运行。 [公开题面](https://www.gitlink.org.cn/OSKYCX/zntczxtzddzntxzjs) · [AIOS 状态](release-timing-02/kernel-status.json) · [复现协议](RELEASE_PROTOCOL.md)
