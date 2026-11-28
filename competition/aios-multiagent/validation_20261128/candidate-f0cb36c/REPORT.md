# Consilium 同版本复验 · 2026-11-28

本次在 Ubuntu 22.04 WSL2 x86_64、Python 3.10.12、Ollama 0.40.16 上复验 Consilium 提交 `f0cb36ccc9a6b7b465c4454b248a814f196138e5`。串行、并发、真实后端联调和公开集评测使用同一份 `qwen2.5:7b` 模型，摘要为 `156bcbf71df68f7a6581fb4ab306ed921b8114d82b6eaeab5c0442785ea9b4c3`。

[统一证据索引](evidence-index.json)记录源码提交、模型、运行环境、评测器和原始文件 SHA-256。WSL 中的 AIOS 安装目录缺少 Git 元数据，使用本批运行期间采集的 [303 文件源码快照](aios-source-files.sha256)标识该安装。快照清单自身的 SHA-256 为 `7f085ff8cfcf96a9900ebf511f0b9a7955918f0b503902540ec6f034a595f831`。

## 串行、四路并发与留出样本

固定输入和评分器 `score_scenarios.score`，每组交替安排串行与并发的先后次序，预热不计入统计。配对耗时降幅先在每组内计算，再取同一场景的中位数。

| 场景 | 配对 | 串行中位秒 | 并发中位秒 | 配对中位降幅 | 完整通过（串行 / 并发） | 最终根因正确（串行 / 并发） |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [库存导出权限](paired-benchmark-30pairs/inventory/benchmark-summary.json) | 5 | 25.22 | 15.06 | 43.68% | 5/5 / 5/5 | 5/5 / 5/5 |
| [镜像缓存与独立信号](paired-benchmark-30pairs/image_cache/benchmark-summary.json) | 3 | 26.93 | 20.03 | 25.65% | 3/3 / 3/3 | 3/3 / 3/3 |
| [队列任务的局部磁盘时间窗](paired-benchmark-30pairs/partial_window/benchmark-summary.json) | 5 | 24.81 | 16.87 | 32.19% | 5/5 / 5/5 | 5/5 / 5/5 |
| [无故障](paired-benchmark-30pairs/no_fault/benchmark-summary.json) | 1 | 18.61 | 14.12 | 24.14% | 1/1 / 1/1 | 1/1 / 1/1 |
| [服务权限](paired-benchmark-30pairs/service_permission/benchmark-summary.json) | 1 | 26.84 | 17.00 | 36.66% | 1/1 / 1/1 | 1/1 / 1/1 |
| [留出权限样本](paired-benchmark-30pairs/permission_holdout/benchmark-summary.json) | 5 | 26.54 | 17.05 | 36.62% | 5/5 / 5/5 | 5/5 / 5/5 |
| [双根因](paired-benchmark-retry/dual_cause/benchmark-summary.json) | 10 | 30.91 | 19.48 | 36.84% | 10/10 / 10/10 | 10/10 / 10/10 |

完整评分通过为串行 **30/30**、并发 **30/30**。最终根因标签正确为串行 **30/30**、并发 **30/30**。性能数字来自固定证据回放。两项正确率来自自建场景的同一评分器。真实后端与公开集复用了运行环境，分别保留工作流校验和公开集评分器的结果。权限留出样本是一个已纳入既往复验的固定场景，本轮做了五组重复配对。

双根因首轮在第 7 组开始时遇到模型连接重置和 Kernel 中断。保留了[首轮原始记录](paired-benchmark-30pairs/dual_cause/)，统计使用相同提交、模型摘要、环境和评分器重新启动后完成的十组配对。

## 真实后端与公开集

- 真实 Linux ThreshCore 工作流完成四项只读取证、三组双向复核，以及七次通过校验的模型输出。[工作流](live/workflow/live-workflow-20261128-154147-6fe7bf.json) · [运行环境](live/environment.json)
- RootCauseBench 四例全部完成。评测器 `causal-retrieval-v3` 在预测完成后加载答案。根因提交命中 **1/4**，首故障服务命中 **3/4**。[原始评测记录](live/public_dataset/public-dataset-evaluation.json)
- 四类有状态角色各占一个 OS 进程。业务 DAG 由 Consilium 的 Python 协调器管理。模型和工具工作项通过 AIOS Agent Factory 接口进入本地适配的进程池，由 AIOS Kernel 调度 LLM 和只读工具调用。
