# 只读挂载归因对照协议

## 研究问题

同一批服务证据、同一端侧模型和同一评分规则下，明确要求挂载专员核对覆盖挂载及其引用，能否提高跨域双根因的完整命中，并减少错误确诊。

| 组别 | 初判 | 两条失败操作的复核 |
| --- | --- | --- |
| 强单 Agent | 单个主诊断 Agent 读取四域观测并整体判断 | 保留整体判断 |
| 冻结提示多 Agent | 共用同一初判 | 按冻结标签中的挂载提示，由服务和安全专员逐项复核 |
| 改进提示多 Agent | 共用同一初判 | 相同分派和证据下，明确把失败操作与挂载观测配对，输出挂载点并引用 A1 |

三组共用当前的证据验证器。两组多 Agent 的差异限于挂载复核的提示。本实验使用麒麟实采观测的回放，计时覆盖 AIOS、本地模型推理与报告收尾。麒麟采集过程单独记录。

## 样本与运行条件

采集 24 个新的受控服务实例。12 例为只读挂载与四类路径故障组合，每类三例。4 例单故障、4 例健康、4 例证据不足。证据不足组保留真实的失败状态并移除操作细节、路径及挂载观测。故障实例保留逐项恢复的记录。预测只读取冻结输入，评分时才使用真值。每个样本用固定随机种子调整三组的执行顺序。

固定 Qwen2.5 7B、AIOS/Cerebrum、相同证据和推理预算上限。保留每组的整体严格通过、完整双根因命中、健康误报、未决、实际调用数、端到端耗时及逐例配对变化。

## 复现入口

在 Windows 使用专用麒麟虚拟机采集。

```powershell
python competition/aios-multiagent/validation_20261129/adaptive/conclusion/capture_batch.py --mount-comparison --out <data> --key <test-ssh-key>
```

在 WSL2 启动隔离的只读 AIOS Kernel，使用同一 Ollama 模型端点。运行预测和评分。

```bash
runner=competition/aios-multiagent/validation_20261129/adaptive/conclusion/compare_roles.py
python "$runner" predict --mount-comparison --data "$data" --out "$results" \
  --kernel http://127.0.0.1:8005 --ollama "$ollama" --kernel-log "$kernel_log" --warmup "$warmup"
python "$runner" score --mount-comparison --data "$data" --out "$results"
```
