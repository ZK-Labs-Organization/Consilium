# 单卡双模型诊断基准

模型使用 Qwen2.5 7B 和 Llama 3.1 8B，两者为 Q4_K_M。隔离 Ollama 监听 Windows 回环端口 11436，允许同时加载两个模型。每模型一个推理槽，按请求统一上下文为 4,096 token。用模型服务返回的 `size` 和 `size_vram` 核对两者是否完整驻留显存。每对计时也记录这个快照。[Ollama 并发说明](https://docs.ollama.com/faq#how-does-ollama-handle-concurrent-requests) · [Llama 3.1 8B 模型信息](https://ollama.com/library/llama3.1:8b)

## 实验设计

- **单卡串并行**　在已知双根因开发例 r09 上并行预热两个模型。随后跑五组配对，每组分别串行和并发发出两份相同的诊断请求，交替安排模式先后。计时为本机通过 Ollama 执行模型请求的耗时，麒麟采集及 AIOS 路由的耗时由历史现场实验记录。两种模式都要收到可解析回答，并核验两个模型完整驻留，才作为有效配对。保留失败分母。
- **诊断互审**　先固定六个已知开发例，四个故障、两个健康。每种条件拿到同一份四路原始证据和追加证据快照。Qwen 和 Llama 各做一次独立首答，再分别走自审和对方复核。同一主模型的两条复核链共用一份首答，预算均为首答、复核、主模型定稿三次。比较完整根因、证据支持、健康判断、恢复及退化个案，同时计算各链推理耗时。
- 这是冻结快照上的开发小测。链中初判、复核和定稿存在先后依赖。串并行计时针对两个可独立发起的请求，单列结果。

## 复现

启动隔离服务，配置对应的模型目录、`OLLAMA_HOST=127.0.0.1:11436`、`OLLAMA_MAX_LOADED_MODELS=2`、`OLLAMA_NUM_PARALLEL=1`、`OLLAMA_CONTEXT_LENGTH=4096`、`OLLAMA_FLASH_ATTENTION=1`。运行器会核对两个模型摘要。

```powershell
$p = 'competition/aios-multiagent/validation_20261129/kylin-live'
$out = "$p/dual-model-pilot-next"
python "$p/dual_model_pilot.py" predict --data "$p/paper-dev-input-v2" --out $out
python "$p/dual_model_pilot.py" score --data "$p/paper-dev-input-v2" --out $out
```

## 实测结果

RTX 5060 Ti 的总显存为 16,311 MiB。预热后整卡使用 12,917 MiB，Ollama 对两个模型均报告完整 GPU 驻留。五组串并行配对的每轮也都确认两者完整驻留。[驻留记录](dual-model-pilot-01/residency.json) · [冻结配置](dual-model-pilot-01/protocol.json)

### 同卡串并行

| 配对 | 串行（秒） | 并发（秒） | 耗时降幅 |
| --- | ---: | ---: | ---: |
| 1 | 3.521 | 3.339 | 5.17% |
| 2 | 3.513 | 3.335 | 5.06% |
| 3 | 3.475 | 3.338 | 3.95% |
| 4 | 3.437 | 3.342 | 2.76% |
| 5 | 3.500 | 3.322 | 5.10% |

五组都有效，串行中位 **3.50 秒**，并发中位 **3.34 秒**，配对耗时降幅中位 **5.06%**。同一模型的两种模式发送完全相同的请求，10 对输出的 JSON 均相同。并发请求的客户侧时间窗口每组都有交叠。该负载的同卡收益低于赛题的 20% 门槛，赛题原四角色现场链路另有独立计时。[逐对结果](dual-model-pilot-01/timing/summary.json) · [一致性审计](dual-model-pilot-01/audit.json)

### 诊断和复核

| 条件 | 根因及证据正确 | 状态与全部根因正确 | 健康判断正确 | 估算的各链中位耗时（秒） |
| --- | ---: | ---: | ---: | ---: |
| Qwen 独答 | 1/4 | 1/4 | 2/2 | 1.60 |
| Llama 独答 | 0/4 | 0/4 | 2/2 | 1.34 |
| Qwen 自审 | 2/4 | 2/4 | 1/2 | 4.57 |
| Qwen 主答，Llama 复核 | 2/4 | 2/4 | 2/2 | 3.42 |
| Llama 自审 | 0/4 | 2/4 | 2/2 | 4.16 |
| Llama 主答，Qwen 复核 | 0/4 | 2/4 | 1/2 | 4.40 |

各链的耗时累加首答、复核和定稿。共享首答在每条链的估算中计一次。四条复核链均使用三次模型调用，所有请求均正常完成。在健康冲突例 r06 中，Qwen 自审把目标服务误判为故障，换用 Llama 复核后保持了正确的健康结论。反向换审时，同一例由正确健康降为证据不足。两个方向的故障命中都没有超过各自的自审控制。该样本中观察到异模型可能影响对冲突证据的判断，稳定增益仍需独立留出验证。[逐例评分与纠错对照](dual-model-pilot-01/score.json) · [82 对原始请求、响应与计时](dual-model-pilot-01/requests-responses.zip)
