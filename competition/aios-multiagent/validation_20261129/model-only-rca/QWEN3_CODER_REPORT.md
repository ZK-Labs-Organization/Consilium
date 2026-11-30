# Qwen3-Coder 公开子集单模型复测

2026 年 11 月 30 日，使用 Windows 同一台主机上的 Ollama 0.40.16，评测本地 `qwen3-coder:30b`。Ollama 标识为 30.5B 参数、Q4_K_M 量化，模型文件 18.56 GB，摘要见运行身份。对照为归档的 Qwen2.5 7B。 [模型身份](qwen3-coder-30b/identity.json) · [GPU 与实际加载状态](qwen3-coder-30b/environment.json)

## 逐例结果

| 公开场景 | Qwen2.5 7B | Qwen3-Coder 30B | 30B 耗时 |
| --- | --- | --- | ---: |
| Checkout N+1 延迟 | 命中 | 命中 | 76.41 秒 |
| Inventory 连接池耗尽 | 命中 | 命中 | 49.21 秒 |
| 日志写满磁盘 | 未命中 | 命中 | 24.66 秒 |
| Payment 空指针崩溃 | 未命中 | 命中 | 27.19 秒 |
| 精确命中 | **2/4** | **4/4** | **中位 38.20 秒** |

复测逐例保持归档的模型消息、无排序候选、输入指纹、32K 上下文、温度、随机种子、输出上限和 SHA 精确评分器。四例每例一次有效推理，均正常结束。Qwen2.5 7B 的归档耗时中位数为 4.65 秒。两次模型运行的放置、实例与缓存状态可能影响耗时。这组四例对比同时改变模型家族、参数规模和训练方向，属于模型敏感性观察。赛题验收继续采用端侧 7B/8B 的既有证据。 [逐例请求一致性审计](qwen3-coder-30b/comparison.json) · [7B 原始评分](score.json) · [30B 原始评分](qwen3-coder-30b/score.json)

## 加载调整

RTX 5060 Ti 16 GB 上按默认内存分配启动 32K 时，四个请求均在模型加载阶段返回 HTTP 500。Ollama 日志记录了 CUDA Host 缓冲区分配失败和 CUDA 计算缓冲区显存不足。改用 `num_gpu=32`、`num_batch=128` 和 `use_mmap=true`，让主机内存与显存共同承载，保留 32K 和原评测设置。 [首次加载失败记录](qwen3-coder-30b-initial/score.json)

```powershell
$d = 'competition/aios-multiagent/validation_20261129/model-only-rca'
$out = 'competition/aios-multiagent/validation_local/qwen3-coder-30b'
python "$d/run_with_offload.py" predict --out $out --endpoint http://127.0.0.1:11434 --model qwen3-coder:30b --digest 06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca
python 'competition/aios-multiagent/tools/model_only_rca.py' score --out $out
```

运行前创建输出目录的父目录，模型预测结束后再执行评分。
