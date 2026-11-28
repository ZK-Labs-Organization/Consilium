# 单模型独立根因提交评测

2026 年 11 月 29 日在 Windows 宿主机本地 Ollama 运行。使用与已归档多 Agent 公开集同摘要的 Qwen2.5 7B，模型、上下文和评测代码指纹见[运行身份](identity.json)。

## 评测方法

- 对每个事件仅调用一次单模型。输入沿用公开集的证据抽取方式，包含告警、指标、日志摘要、调用链、部署、开关和所提供的全部候选提交及 diff。
- 提交按固定散列顺序排列。请求中移除检索得分和排序，保留事件证据，不给出预计算因果判断、根因标签、角色答案或事后纠错提示。
- 模型可返回一个完整 SHA 或弃答。预测阶段保存四例请求和原始响应，生成完成清单并固定文件哈希。评分命令核验清单后加载答案，以完整 SHA 精确匹配。弃答、格式错误和推理失败计入总分母。

## 实测结果

| 场景 | 模型看到的提交数 | 根因提交精确命中 |
| --- | ---: | --- |
| Checkout N+1 延迟 | 41 | 命中 |
| Inventory 连接池耗尽 | 49 | 命中 |
| 日志写满磁盘 | 8 | 未命中 |
| Payment 空指针崩溃 | 13 | 未命中 |
| 合计 | | **2/4** |

四例均返回有效的候选 SHA。[逐例结果和模型原始输出](score.json)

同四例的历史检索首项为 3/4，历史多 Agent 流程为 1/4。当前单模型运行采用未排序的全候选集与单次直接调用，历史流程使用带有检索线索的不同输入、角色交接及不同运行环境，不能把三组结果解释为同条件下的协作增益。该公开子集已用于历史复验，四例的 2/4 是本次评测方法的实测结果。

## 复现

从仓库根目录执行，输出目录须尚未创建。以下示例假设隔离 Ollama 在本机 11435 提供相同摘要的模型。脚本默认端口为 11434，可通过 `--endpoint` 指定实例。

```powershell
$tool = 'competition/aios-multiagent/tools/model_only_rca.py'
$out = 'competition/aios-multiagent/validation_local/model-only-rca'
New-Item -ItemType Directory -Path (Split-Path $out) -Force | Out-Null
python $tool predict --out $out --endpoint http://127.0.0.1:11435 --digest 156bcbf71df68f7a6581fb4ab306ed921b8114d82b6eaeab5c0442785ea9b4c3
python $tool score --out $out
```
