# Public dataset supplement

自建故障样本继续用于 Linux 后端工具取证、权限边界、真实故障注入和串并行性能比较。公开数据用于补充跨来源根因分析，不与自建集的端到端正确率或耗时合并。

## 已引入：RootCauseBench 四场景子集

仓库固定保存 [EdgeDelta RootCauseBench](https://github.com/edgedelta/root-cause-bench) 中四个公开场景：

- `checkout-latency-n-plus-one`：请求延迟与数据库扇出；
- `inventory-connection-pool-exhaustion`：连接池耗尽与延迟出现；
- `logging-debug-disk-fill`：日志增长与磁盘压力；
- `payment-nil-deref-panic`：服务崩溃与错误率上升。

数据固定在上游提交 `fee0cc3c9c4c202c3b512d5e50c67d3820339f64`，含告警、日志、指标、调用链、变更记录、部署和开关信息。上游场景是公开的合成/重构事件快照，适合验证证据归纳与“从变更中找根因”能力，不代表真实生产事故日志。副本按上游 Apache-2.0 许可证分发，许可证和来源记录随数据保存。

适配器 `integration/public_dataset_adapter.py` 只读取 `input/`；答案保存在独立的 `answers/` 目录，模型分析完成后才由评测器读取。角色各自得到指标、日志、变更/调用链、策略边界四类输入。每个样本记录源文件 SHA-256、AIOS Agent 执行 ID、OS 进程 PID、双向消息、预测提交和标签对比。

## 候选版结果

2026-11-28 提交 `f0cb36c` 的 WSL2 实跑使用 Qwen2.5 7B 和评测器 `causal-retrieval-v3`。四例均完成，根因提交命中 **1/4**，首故障服务命中 **3/4**。

| 场景 | 根因提交 | 首故障服务 |
| --- | --- | --- |
| Checkout 延迟 | 未命中 | 命中 |
| Inventory 连接池耗尽 | 未命中 | 命中 |
| 日志写满磁盘 | 未命中 | 未命中 |
| Payment 服务崩溃 | 命中 | 命中 |

[原始记录](validation_20261128/candidate-f0cb36c/live/public_dataset/public-dataset-evaluation.json)与[证据索引](validation_20261128/candidate-f0cb36c/evidence-index.json)记录本次评测结果和模型身份。

从同一份归档取出每例已记录的检索首项，根因提交命中 **3/4**。真值在四例的检索短名单中都存在。这个事后对照说明本批的后续综合判断没有提高提交命中，具体原因仍需对照实验拆分。[逐例 SHA、排名与复算方式](validation_20261129/metric-audit/README.md#公开集检索基线)

## 单模型独立根因定位

不把预计算规则、检索排序或其他角色报告发给模型。单次调用在原语料提供的全部提交和多源证据上独立选择 SHA，冻结预测后精确评分。宿主机本地 Qwen2.5 7B 在这四例上命中 **2/4**。[独立评测与逐例记录](validation_20261129/model-only-rca/REPORT.md)

## 评测边界

RootCauseBench 的主标签是根因提交 SHA，而本项目自建实测的重点是 Linux 主机与 ThreshCore 后端的只读诊断。两项结果分别呈现：公开集检查跨证据根因定位，自建集检查实际工具取证、协作流程、固定标签下的完整通过数及并发提速。公开集的成绩不能替代真实后端故障注入，也不计入赛题自建场景主成绩。

使用当前 AIOS、模型与隔离后端一起运行：

```bash
python competition/aios-multiagent/integration/run_phase2_live.py \
  --kernel-port 8005 --include-public-dataset
```

脚本只接受空闲的隔离端口（8004–8007），不会覆盖正在运行的 Kernel。公开集结果写入该次运行目录下的 `public_dataset/public-dataset-evaluation.json`。公开评测失败、模型输出格式失败和根因预测错误分别记录；不要把“流程跑完”当成“答案正确”。

公开子集规模为四例，只作为当前版本的小规模外部补充验证。正式答辩若报告数据集准确率，应扩充样本、固定完整筛选规则与模型配置，并重复运行报告区间。
