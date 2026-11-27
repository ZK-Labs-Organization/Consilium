# 磁盘与日志复核纠错及验收

## 问题

上一轮同证据对照中，四智能体在库存导出样本上 5/5 次确认配置权限故障，但完整审计只通过 1/5。四次失败都出现在 E1/E2 复核。E2 没有提供挂载标识和完整观测时间窗，模型却选择了「挂载与时间窗都冲突」的标签。程序当时只校验了冲突代码，没有约束该标签和审计说明。[修复前同证据试验](../same_evidence_comparison/REPORT.md)

## 修复

磁盘智能体与日志智能体的复核仍走原工作流。应用先从 E1/E2 计算挂载和时间窗各自的对比结果，分别为一致、不一致或缺少可比数据，再用这一结果约束可接受的复核结论。审计说明直接引用源数据核验结果。日志权限错误保留为日志观测，服务根因仍由后续 E2/E3 比较确认。条件和文本均由源证据计算，样本真值只用于评分。既有双根因场景仍走原有复核路径。

本轮新增队列任务样本。两个来源的挂载标识确实不同，但日志观测缺少结束时间。通过条件包括只报告挂载冲突，保留时间窗缺失，并在证据不足时不确认根因。

第一批复验又发现日志字段问题。库存导出的 E2 写着 `EACCES (permission denied)`，日志 Agent 把错误码和说明一起填进 `error_code`。这是字段格式错误，配置权限根因和三项会诊结论在该轮已经正确。最终候选版从源日志提取唯一明确的符号错误码，并验证 Agent 返回的字段。遇到多个明确错误码时，程序不把其中一个当作唯一答案。评分规则保留原样。[首次复验的示例记录](results/inventory/measurement-1-w4-a0223ba8.json)

## 重点样本复验

| 样本 | 串行完整通过 | 四路并发完整通过 | 复核结果 |
|---|---:|---:|---|
| 库存导出权限故障 | 5/5 | 5/5 | 挂载和时间窗都缺少可比数据，权限错误来自 E2 |
| 图像缓存矛盾证据 | 3/3 | 3/3 | 挂载和时间窗都有已证实冲突 |
| 队列任务部分观测 | 5/5 | 5/5 | 仅有挂载冲突，缺少完整时间窗 |

把库存导出本轮结果交给上轮同一份审计评分器，四路并发由修复前的 1/5 提高到 5/5。三个重点样本的 26 次正式运行均通过完整评分。原故障样本和新样本都没有出现无依据的冲突标记。[库存导出](verified_results/inventory/benchmark-summary.json) · [图像缓存](verified_results/image_cache/benchmark-summary.json) · [队列任务](verified_results/partial_window/benchmark-summary.json)

正常巡检、原服务配置权限故障和上一批账务导出留出样本各补跑 1 组，6 次都通过。它们用于核对已有流程，样本量按单组回归记录。[正常巡检](verified_results/no_fault/benchmark-summary.json) · [服务权限](verified_results/service_permission/benchmark-summary.json) · [账务导出](verified_results/permission_holdout/benchmark-summary.json)

## 当前版本赛题基准

修复版 `fdcffc3` 对原双根因场景重跑 10 组，串行和并发各 10/10 完整通过。串行中位耗时 29.318 秒，四路并发中位耗时 18.950 秒。配对耗时中位减少 36.56%，bootstrap 95% 区间为 32.75%–38.52%，达到赛题的 20% 门槛。[双根因基准](verified_results/dual_cause/benchmark-summary.json)

本轮最终候选版覆盖 7 个固定或新增样本，共 26 组正式配对，串行和四路并发各 26/26 完整通过。复算了逐轮评分、证据充足性、会诊回复、只读边界和配对耗时。结果反映这些样本在 Ubuntu WSL2、同一 AIOS Kernel 和 `qwen2.5:7b` 下的表现。单智能体对照和修复前结果继续保留在上轮报告。试验结束后，独立 Kernel 8005 已停止。[复算汇总](verified_results/review-verification.json) · [环境和源码哈希](verified_results/source-manifest.json)

## 复现

使用 Ubuntu WSL2 中的 AIOS Python 环境和本地 Ollama `qwen2.5:7b`。以下命令在仓库根目录运行。先确认 8005 端口空闲。在 Windows Git 创建的工作树上，可从 PowerShell 读取完整提交哈希，并将其赋给 `commit`。

```bash
suite=competition/aios-multiagent/validation_20261127/disk_log_review_followup
commit=$(git rev-parse HEAD)
out=$(mktemp -d)
export AIOS_OLLAMA_HOST_OVERRIDE=http://127.0.0.1:11435
# 模型运行在 Windows 宿主时，将该地址换成 WSL 可达的宿主网关地址。
bash "$suite/run.sh" "$out/results" "$commit"
```

运行脚本按场景交替测量串行和四路并发，保留预热、正式轮次、场景评分和 Kernel 审计。每次使用新的输出目录。库存与图像缓存样本另用上轮同证据试验的审计规则复算，保留相同的通过口径。
