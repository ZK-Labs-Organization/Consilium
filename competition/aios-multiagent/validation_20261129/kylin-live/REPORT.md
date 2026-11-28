# 银河麒麟真实后端验收

2026-11-29，银河麒麟高级服务器 V11（Swan25）运行于 QEMU LoongArch64。实际 Java 和 MariaDB 在麒麟来宾内，AIOS 在 WSL2，Qwen2.5 7B 在 Windows 宿主机。该结果覆盖此次分布式部署的真实取证链路。AIOS 和模型运行环境分别以 WSL2 和 Windows 记录。

后续保存了[麒麟现场 20% 门槛复验及同证据诊断对照](FOLLOWUP.md)。本页记录首次验收与最初的现场、根因测试。

## 环境与首次失败

原 8088 后端正常提供健康接口和普通账号登录，但工具目录没有 `operationPermissions`。一次跨主机明文 HTTP 和一次直接使用旧后端的 HTTPS 流程分别遇到传输要求和工具契约拒绝。麒麟 SSH 策略禁止端口转发，因此测试链路使用新的专用 HTTPS 入口，并核验本次来宾证书。

同一来宾中新增非 root 的隔离 Java 实例，端口 8097，使用独立 MariaDB schema。验证制品摘要为 `70c8f726c279da05ee196e1212387d537875ccb8fa1c23cb2765674f829bf288`。Java 17 LoongArch64、MariaDB 10.5.29 和 8 个成功迁移已实测。原 8088 服务同时保持健康。WSL 经专用虚拟网卡访问 HTTPS 验证入口，Nginx 将其转发到 8097。[来宾实测环境](guest-environment.txt)

## 四角色真实取证验收

| 检查项 | 实测 |
| --- | --- |
| 模型与后端确认 | 原摘要 `156bcbf7…b4c3`，来宾返回 Kylin 和 LoongArch64，登录为普通测试账号 role 0 |
| 工具目录 | DiskTool、LogAnalysisTool、SystemdTool 均在线且包含操作权限 |
| 四路实际取证 | 磁盘、日志、服务和安全策略全部成功，运行记录有四个独立角色进程 |
| 双向复核及汇总 | 三组双向复核共 6 条消息，7 次模型输出均通过校验，任务图全部成功 |
| 操作权限 | Kernel 关闭写能力。本轮最终报告保留根因未确认 |
| 记录与耗时 | CLI 日志与审计 JSON 已落盘，单次四路用时 33.24 秒 |

受测提交为 `ce9f3d0`。[工作流及审计 JSON](isolated-01/workflow/live-workflow-20261129-012143-bde47d.json) · [工具目录检查](isolated-01/tool-catalog-status.json) · [预检与模型身份](isolated-01/preflight.json)

## 单模型独立诊断

在同一来宾用专用非特权 systemd 单元读取专用测试文件。正常对照使用可读权限，第二例切换到只有属主可读的权限。两次退出状态及故障日志均真实采集。模型没有收到答案文件、规则布尔值、其他角色的结论或纠错提示。评分检查状态、准确路径及错误代码。

| 观察 | 实测真值 | 模型结果 |
| --- | --- | --- |
| A 正常读取 | 退出 0，无故障 | 正确返回 healthy，无误报 |
| B 权限故障 | 退出 1，日志 Permission denied，专用配置文件对该用户不可读 | 输出开头为 healthy，达到生成上限导致 JSON 不完整，判失败 |

严格通过 1/2，其中故障样本命中 **0/1**。健康观察正确算作无误报，并非根因命中。此项两例用于验证真实来宾中的测量和判分方式，公开集提交级定位仍在独立报告中。[控制案例评分](model-control-01/score.json) · [故障原始模型输出](model-control-01/B.response.json)

## 现场串并行探索性对照

三组均使用同一 AIOS 版本、隔离后端、模型摘要和现场取证工作流。交替安排先运行串行或并发。每轮重新读取系统状态，未做固定证据回放。

| 配对 | 串行（秒） | 四路并发（秒） | 配对耗时降幅 |
| --- | ---: | ---: | ---: |
| 1 | 25.95 | 18.02 | 30.57% |
| 2 | 24.57 | 24.31 | 1.07% |
| 3 | 24.85 | 20.74 | 16.54% |

六次工作流全部通过。串行中位 24.85 秒，四路并发中位 20.74 秒，配对降幅中位 **16.54%**，低于 20%。固定证据回放的历史结果另行归档，这批现场对照不用于替代固定输入的性能判定。[配对汇总及原始运行](live-pairs-01/pairs/summary.json)

## 复现入口

在 WSL 仓库根目录，先照本机 QEMU 服务器说明确认证书、专用虚拟网卡转发和隔离后端。运行器会注册临时普通账号用于验证，并在退出时关闭本次启动的 Kernel。原有后端和专用验证实例继续在来宾中运行。

```bash
project=competition/aios-multiagent
run="$project/validation_20261129/kylin-live/run.sh"
bash "$run" "$HOME/consilium-kylin-live-new" "$(git rev-parse HEAD)"
KYLIN_LIVE_TIMING=1 bash "$run" "$HOME/consilium-kylin-paired-new" "$(git rev-parse HEAD)"
```
