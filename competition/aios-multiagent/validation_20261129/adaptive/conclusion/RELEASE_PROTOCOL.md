# 参赛候选版验收协议

## 麒麟 HTTP 工作台

在 QEMU 银河麒麟 V11 LoongArch64 中部署独立 Java/MariaDB 实例。WSL2 执行 AIOS/Cerebrum，Windows 本地 Ollama 提供固定 Qwen2.5 7B。来宾普通账号读取系统状态，HTTP 使用后台普通账号。三个实跑用例为父路径错误、健康目标旁有失败单元以及证据不足。通过要求包括目标状态正确、真实 HTTP 取证的来源摘要一致、诊断标记正确、只读且从工作台导出同一审计。确诊例须有正确操作路径、致因对象、20 号 errno 和可追溯引用。证据不足例须保留失败状态及人工复核。

隔离实例可显式配置 `THRESHCORE_SERVICE_EVIDENCE_DIR`。受信任的服务日志采集进程将本次失败的 stderr 原子发布到该目录，文件使用 `<unit>.<InvocationID>.stderr`。Java 仅在当前单元失败、普通状态输出无路径证据时查询当前 InvocationID，按既有读路径策略、有界读取同次记录。未配置、调用 ID 不符或文件缺失时继续使用普通状态输出。该交接无需赋予应用全局 journal 读取权限。

## 固定竞赛工作流的性能

同一参赛候选提交、制品、模型摘要、运行环境、工作流和评分器。对同一最新麒麟后端重新取证，预热一组，再做 6 组一工作者与四工作者的配对。交替先跑顺序。AIOS 使用四个逐请求队列消费者，隔离 Ollama 固定四并行槽。完整工作流逐对中位降幅至少 20%，任务图单列，全部失败和预热保留。用真实审计核对四个角色、四个根取证节点、三组跨角色双向消息及前置依赖。

## 20 例冻结留出

在麒麟来宾采集 20 例受控 systemd 观测。14 例可诊断故障（其中 6 个双根因，4 个路径与独立只读挂载组合）、4 例健康、2 例路径元数据隐藏但状态已知。每例同时跑新版动态策略和可并行取证的强单 Agent，逐例固定种子调整执行顺序。同一输出契约、真值、模型目标、预算和观测范围。先按需补查再定稿，强单 Agent 预取全部四域，可自查，动态组可以申请第二模型。证据链验证在模型作答之后进行，路径、所处挂载及其只读标记必须支持所给致因对象。判断错误、健康误报、拒判、调用成本和耗时分别计分。现场采集发生于麒麟，留出的计时包含工作流、模型、冻结证据本地回放，现场采集网络计入独立串并行实验。

```bash
d=competition/aios-multiagent/validation_20261129/adaptive/conclusion
CONSILIUM_RELEASE_STUDY=1 CONSILIUM_BENCHMARK_RUNNER="$d/compare_conclusion.py" \
  bash "$d/../contrast/run.sh" "$d/release-holdout" "$d/release-results-next"
```

## 现场复现入口

在待验收提交的独立工作树运行。先按上文准备隔离麒麟后端、测试证据和受信任的 HTTPS 证书。在宿主加载固定的 Qwen2.5 7B，配置四个并行槽和 4096 上下文。日志路径须是隔离后端的实际日志文件，测试单元清单应按本次来宾创建的单元名填写。

```bash
p=competition/aios-multiagent/validation_20261129
candidate=cf13469f820845cc8b26a39ca6922f35e3d265d6
export KYLIN_VALIDATION_CA=/path/to/validation-ca.pem
export THRESHCORE_LOG_PATH=/path/on/kylin/backend.log
export AIOS_INTEGRATION_LLM_WORKERS=4
KYLIN_CONTEST_CASES=/path/to/live-cases.json \
  bash "$p/kylin-live/run.sh" /path/to/new-smoke-dir "$candidate"
KYLIN_LIVE_TIMING=1 KYLIN_LIVE_PAIRS=6 KYLIN_LIVE_WARMUP=1 \
  bash "$p/kylin-live/run.sh" /path/to/new-timing-dir "$candidate"
```

工作台清单可参照[本次用例](release-live-04/cases.json)。串并行汇总写入输出目录的 `pairs/summary.json`，每条 `pair-*.json` 记录角色、消息与任务事件。
