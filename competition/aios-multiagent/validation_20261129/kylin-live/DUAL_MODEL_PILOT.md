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
