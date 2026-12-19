# Consilium 竞赛复验

使用独立测试来宾、只读取证账号和新的输出目录。记录候选提交、模型摘要、制品摘要以及是否使用相同硬件。历史验证目录保存当时的结果。本页命令用于生成新结果。

## 一、采集和冻结麒麟案例

在 Windows 仓库根目录运行。准备已授权的隔离麒麟来宾，SSH 端口使用实验环境的本机 10023。

```powershell
python competition/aios-multiagent/validation_20261129/adaptive/conclusion/capture_batch.py --competition-holdout --key <测试SSH私钥路径> --out <新数据目录>
```

采集器在隔离测试服务上验证初始故障、逐项解除和全部解除。计划包括 8 个双根因、2 个可诊断单根因、4 个健康和 2 个证据不足案例。每次新采集使用独立案例标识。清单记录 `inputs.json`、`truth.json` 和 `interventions.json` 的 SHA-256。预测只读取冻结输入，评分阶段才读取真值。

## 二、四组角色消融

在 WSL 仓库根目录运行。使用独立 Ollama 和已有的 AIOS/Cerebrum 测试环境。

```bash
p=competition/aios-multiagent
export CONSILIUM_PRIMARY_ONLY=1
export CONSILIUM_FULL_ROLE_STUDY=1
export CONSILIUM_STUDY_REPEATS=3
export CONSILIUM_EXPECTED_PRIMARY_DIGEST=<模型SHA256>
export CONSILIUM_BENCHMARK_RUNNER="$p/validation_20261129/adaptive/conclusion/compare_roles.py"
bash "$p/validation_20261129/adaptive/contrast/run.sh" /path/to/holdout16 /path/to/new-ablation
```

对照包括强单 Agent、单 Agent 逐项复核、独立专员复核、带协调消息的专员复核。两组专员使用相同的角色和局部证据，协作组额外收到协调者对当前操作的候选。每次重复独立打乱组序。应用相同模型、请求上限和评分器，并记录实际调用及 token 回执。该实验从冻结材料复现协作机制，工作台现场验收另行执行。

3 轮、16 例、4 组共 192 个预测。每轮保留运行、控制组差异和严格得分，同时报告独立案例数、每例正确轮数及全部轮次正确的案例数。

## 三、三框架同底座对照

在能导入本仓库 AIOS/Cerebrum 依赖的独立 Python 环境安装 `langgraph==1.2.25` 和 `autogen-core==0.7.5`。预先固定案例清单。以下命令用每个选定案例跑三轮。

```bash
python competition/aios-multiagent/tools/framework_comparison.py predict \
  --data /path/to/holdout16 --out /path/to/new-framework-run \
  --ollama http://127.0.0.1:11435 --model-digest <模型SHA256> \
  --case <预先固定的案例ID> --case <另一案例ID> --repeats 3
python competition/aios-multiagent/tools/framework_comparison.py score \
  --data /path/to/holdout16 --out /path/to/new-framework-run
```

此对照让 Consilium Runtime、LangGraph StateGraph、AutoGen Core 消息运行时执行同一个两路复核与汇总任务，共用同一份冻结观测、Ollama 模型、提示和评分器。每轮限三次模型调用，每次上下文 8192、输出 384 token。保留计时、模型答复、引用和失败。范围是固定观测上的编排运行时对照。框架的默认自由规划和 AIOS 内核效应另行评价。

也可用相同的框架图比较真实工具链。预测时通过 `--live-unit <测试服务>` 和 `--live-kernel http://127.0.0.1:8005` 代替 `--data` 与 `--case`。每个框架每轮均通过同一只读 AIOS 采集器重新获取四域证据，另存取证耗时及证据指纹。随后用 `score --out <本轮目录> --live-oracle <独立验证清单>` 判分。固定观测与现场数据分别报告。

## 四、真实双根因与串并行

在隔离麒麟来宾中用测试用户运行系统服务。测试操作员以 root 运行下列脚本，在取证后端已经允许读取的独立测试目录创建临时用例。

```bash
python3 competition_live_fixture.py --parent /tmp/<隔离实例>/logs \
  --stderr-dir /tmp/<隔离实例>/logs/service-stderr > live-oracle.json
```

实验后端启动时配置相同的 `THRESHCORE_SERVICE_EVIDENCE_DIR`。脚本会把目标调用的实际 stderr 按服务名和调用 ID 写入该目录。后端按作用域和调用 ID 核对读入。

在新建隔离后端上先核对工具的实际执行条件。后端用 `AGENT_RUN_AS_USER` 指定既有低权限账号。用该账号检查 `df -hP` 能成功，`systemctl show` 能读取目标服务的调用 ID。目标故障服务的 `systemctl status` 退出码可以是 3，应同时检查输出是否显示正确服务及失败状态。固定的服务状态、失败服务列表和调用 ID 查询沿用普通账号，验收无需为这些查询配置额外 sudo 权限。WSL 侧把 `THRESHCORE_LOG_PATH` 指向后端现有 `agent.paths.read-prefixes` 范围内的普通测试日志文件。

健康检查和工具目录检查都通过后，先设置 `KYLIN_LIVE_PAIRS=1` 和 `KYLIN_LIVE_WARMUP=0` 运行一对。核查原始记录是否有 E1–E4，E3 是否含目标服务的结构化路径观测，以及两种执行方式是否按独立真值确认根因。流程执行状态只记录是否生成结果。是否达标以 `pairs/summary.json` 的有效配对和正确性字段为准。可用 `THRESHCORE_TIMEOUT_SECONDS` 为新的复验批次统一设置工具 HTTP 请求时限，串行与并行使用同一配置并在报告记录。若缺少证据，查看 `kernel/tool-events.jsonl` 中相应动作的结果，再检查后端运行账号或日志读取路径。日志角色如果读取的是同一次服务调用的 stderr 副本，应在报告标明它和服务角色数据同源。

脚本验证两处故障都存在、分别解除其中一处、两处均解除时的实际系统服务结果。评测脚本读取 oracle 比对根因，工作流只拿服务名。保存 oracle 并传到 WSL，执行：

```bash
p=competition/aios-multiagent
export KYLIN_LIVE_TIMING=1 KYLIN_LIVE_PAIRS=6 KYLIN_LIVE_WARMUP=1
export KYLIN_LIVE_ORACLE=/path/to/live-oracle.json
export KYLIN_EXPECTED_MODEL_DIGEST=<模型SHA256>
bash "$p/validation_20261129/kylin-live/run.sh" /path/to/new-live-run "$(git rev-parse HEAD)"
```

同一个登录会话内，重叠的只读目录请求可共享一次后端查询，服务端仍按每次工具请求校验。已完成的目录查询不会用于以后发起的请求。对照时可以通过 `AIOS_COALESCE_READ_CATALOG=0` 关闭该机制，并在批次记录是否启用。

低风险双路径故障可以单独试验 `AIOS_OVERLAP_INITIAL_REVIEW=1`。只有四路已各自取证、两条路径都有明确阻断点、且预算能保留后续复核时，才让总诊断和三组角色复核同批提交。最终仍按证据指纹检查复核是否适用。记录 `INITIAL_REVIEW_OVERLAP` 可确认该方案实际触发。

为各模式保存根因链、三组复核、模型和工具工作量、分阶段耗时与端到端耗时。两种模式均命中根因且工作量匹配才纳入缩时计算。所有正式配对保留在分母内。评测门槛需要每对可比且配对中位缩时达到 20%。正式报告同时列出无效配对、失败原因和部署拓扑。

## 五、只读挂载与路径异常的诊断复验

首轮消融的两个「上级路径异常＋只读挂载」案例都拿到了候选。一个案例把只读挂载内的 `actual.log` 作为根因对象，另一个把失败的 `release.conf` 作为路径根因对象。可从原始预测中定位 `h56f1513553` 与 `h60c0875245` 的 `OPERATION_CANDIDATE_MERGE`。对应批次三轮均未同时定位到正确对象。[逐例评分](validation_20261208/ablation/score.json) · [原始预测](validation_20261208/ablation/predictions.zip)

下一批验收要分开核对失败操作路径、实际阻断的路径组件和只读挂载点。验证用例应包含嵌套挂载、可写的邻近挂载、路径观测不足及健康对照。挂载判断以该操作命中的实际挂载及其只读选项为依据。逐项解除故障并记录真值，另采新实例计分。本批案例可作回归检查，历史得分按原版本保留。

新批次可只运行协作组，生成原始预测后另存校验派生结果。该过程使用每次专员调用记录中的原始证据快照，评分阶段再读取冻结真值。

~~~bash
p=competition/aios-multiagent
f="$p/validation_20261129/adaptive/conclusion"
export CONSILIUM_ROOT_VERIFICATION_STUDY=1
export CONSILIUM_BENCHMARK_RUNNER="$f/compare_roles.py"
export CONSILIUM_PRIMARY_ONLY=1
export CONSILIUM_EXPECTED_PRIMARY_DIGEST=<模型SHA256>
export PYTHONPATH="$PWD/$p/integration:$PWD/$p/tools"
bash "$p/validation_20261129/adaptive/contrast/run.sh" /path/to/frozen /path/to/baseline
python "$f/verify_operation_roots.py" --source /path/to/baseline/comparison --out /path/to/verified
python "$f/compare_roles.py" score --cooperative-only --data /path/to/frozen --out /path/to/verified
~~~

基准和派生成绩以各自的 `score.json` 为准。比较相同案例的严格得分、双根因命中和误报，并核对模型调用数一致。现场调用的权限和串并行计时仍按现场协议另行复验。
