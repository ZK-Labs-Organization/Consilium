# 自适应调度验收记录

受测代码 `4e19022`。验证内容为工作台、任务分派、权限、预算和模型路由。使用 WSL2 Ubuntu 的真实 ThreshCore 隔离后端与本地 AIOS，Windows 的隔离 Ollama 提供 Qwen2.5 7B 和 Llama 3.1 8B。每个现场请求均通过工作台 API 发起，审计下载与完成结果逐项相符。

| 验证范围 | 结果 |
| --- | --- |
| Java 全量 `mvn -B test` | 1,283 项，1,277 通过，6 跳过，0 失败和错误 |
| Python 集成回归 | 28 项通过，覆盖四种策略、启动单进程后绑定新同伴、真实预算限制的逻辑、显存降级和工作台 API |
| Python 评测工具 | 9 项通过 |
| 前端 `npm test` | 9 项通过 |
| 前端构建和工作台脚本 | `npm run build`、`node --check competition/aios-multiagent/web/dashboard.js` 均通过 |

## WSL2 真实调用

| 请求 | 实际策略 | 成功取证 | 通过结构验证的模型调用 |
| --- | --- | ---: | ---: |
| 低风险服务查询 | L1 | 1 | 1 |
| 磁盘与安全策略 | L2 | 2 | 1 |
| 服务查询加指定复核风险 | L1 → L3 | 1 | 3 |
| 跨域查询加指定复核风险 | L2 → L4 | 2 | 3 |

L3、L4 均经 AIOS 完成 Qwen 初判、Llama 复核和 Qwen 定稿。四组的写操作授权均为 false。功能通过表示完成了指定策略、工具调用与报告契约。已有竞赛性能记录继续对应原实验范围。

[真实后端与模型身份](WSL2/preflight.json) · [逐项摘要](WSL2/functional-summary.json) · [L1 审计](WSL2/single.json) · [L2 审计](WSL2/multi.json) · [L3 审计](WSL2/review.json) · [L4 审计](WSL2/multi_review.json)

早期真实调用发现了按需启动角色的同伴绑定失败和模型输出的补查字段不合法。修复采用按实际启动的集合建立同伴身份，并在原 AIOS 模型请求中传递结构化判断契约。上述表格由修复后重新执行的结果生成。

## 银河麒麟真实调用

恢复专用 HTTPS 转发和来宾 Java 后端，确认 QEMU 银河麒麟 V11 LoongArch64、后端健康和普通角色账号。业务与数据库在麒麟来宾，AIOS 在 WSL2，两个模型在 Windows。受测提交 `d8452e6` 与上面的 WSL2 受测提交使用同样的功能代码。

| 请求 | 实际策略 | 成功取证 | 通过结构验证的模型调用 |
| --- | --- | ---: | ---: |
| 低风险服务查询 | L1 | 1 | 1 |
| 磁盘与安全策略 | L2 | 2 | 1 |
| 服务查询加指定复核风险 | L1 → L3 | 1 | 3 |
| 跨域查询加指定复核风险 | L2 → L4 | 2 | 3 |

四条路径均成功返回审计。L4 报告保留人工复核状态，所有请求的写授权均为 false。测试期间麒麟后端在冷启动阶段返回过 502，等待健康检查通过后运行，启动期间的响应未计入功能通过。

[麒麟后端与模型身份](Kylin/preflight.json) · [逐项摘要](Kylin/functional-summary.json) · [L1 审计](Kylin/single.json) · [L2 审计](Kylin/multi.json) · [L3 审计](Kylin/review.json) · [L4 审计](Kylin/multi_review.json)
