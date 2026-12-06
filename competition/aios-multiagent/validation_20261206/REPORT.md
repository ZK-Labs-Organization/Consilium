# 2026-12-06 参赛交付验收

## 固定双根因回放

独立检出代码提交 `28aeff12b465b68d1fb1af3019f9dc3a947ef80f`，在已有 AIOS Python 环境的 Ubuntu 22.04 WSL2 中启动独立 Kernel，由 Windows Ollama 提供 Qwen2.5 7B。一次固定场景回放通过，工作流耗时 24.18 秒，包括四角色任务和三组双向问答。完整审计包含四个不同的角色进程、两个预期根因和只读边界。查看 [回放报告](quick-replay/report.json) 及其 `audit` 指向的原始结果。该次数值用于验收回放入口。

## 新采集的麒麟根因对照组

在 QEMU 银河麒麟 V11 LoongArch64 的隔离测试服务上采集 8 例。包括 4 例双根因、2 个旁边存在故障的健康目标、1 例可诊断单根因、1 例目标已失败但路径数据不足。样本沿用已有故障类别，重新生成目标与现场观测。清单冻结了同一批输入、真值和故障干预回执的 SHA-256，预测只读输入，评分阶段才读真值。采集产物记录的检出基线为 `4d5bc61`，实际运行的来宾脚本另有 SHA-256，采集入口的新增选项随后归入 `28aeff1`。

三组共享同一 Qwen2.5 7B 模型摘要与评分器。比较强单 Agent、单 Agent 逐项复核、按角色分工的逐项复核。令单 Agent 逐项复核作为中间组，可分别观察任务拆解和角色分工的影响。端到端计时从回放运行开始到报告及进程收尾完成。现场采集耗时见各自记录。

## 同批回归

初测三组严格通过 1/8、2/8 和 2/8。同一代码版本的补跑复现了这三项通过数。健康目标的状态均判断为正常，但各组都保留了两条邻近故障候选。修复后，最终报告依据观测到的目标状态和因果证据决定是否发布根因，原始推测仍保存在模型回执。双路径根因须逐项覆盖，应引用目标服务的观测证据。

| 对照组 | 严格通过 | 双根因定位 | 健康误报 | 证据不足正确未决 | 模型调用 | 中位耗时（秒） |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 强单 Agent | 4/8 | 0/4 | 0/2 | 1/1 | 8 | 4.11 |
| 单 Agent 逐项复核 | 5/8 | 1/4 | 0/2 | 1/1 | 16 | 6.60 |
| 分角色逐项复核 | 6/8 | 2/4 | 0/2 | 1/1 | 16 | 6.54 |

回归使用同一批观测进行新推理。健康误报按最终报告计算，原始模型候选仍可逐例查看。分角色组比单 Agent 逐项复核多答对一例，模型输出在重跑时也发生变化。这一例差距仅代表本次回放，报告修复直接处理的是健康目标与未证实结论的归属。

[冻结输入和采集指纹](holdout/manifest.json) · [修复前逐例判分](comparison-first/score.json) · [回归执行协议](comparison-regression/protocol.json) · [回归逐例判分](comparison-regression/score.json)



使用同一模型摘要重跑三个对照组。Ollama 使用隔离的单模型端口。输出目录需要是新目录。

```bash
base=competition/aios-multiagent
adaptive="$base/validation_20261129/adaptive"
export CONSILIUM_PRIMARY_ONLY=1
export CONSILIUM_EXPECTED_PRIMARY_DIGEST=845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e
export CONSILIUM_BENCHMARK_RUNNER="$adaptive/conclusion/compare_roles.py"
export AIOS_OLLAMA_HOST_OVERRIDE="http://$(ip route show default | awk 'NR==1 {print $3}'):11435"
bash "$adaptive/contrast/run.sh" "$base/validation_20261206/holdout" ../consilium-matched-role-run
```


## 麒麟 HTTPS 实时取证

同一来宾隔离 Java 制品在冷启动期间曾返回 502。恢复后，以四个角色执行完整只读取证，普通账号与三种工具的操作权限预检均通过。最终归档显示四个独立角色进程、四个初始取证节点、三个有依赖约束的双向问答节点及汇总，所有节点成功，流程耗时约 **23.25 秒**。该运行使用 QEMU 麒麟 Java 后端、WSL2 AIOS 与 Windows 本地 7B 推理。它为新入口提供一条端到端验证；历史并发降幅仍引用原六组配对。

[环境预检](kylin-live/preflight.json) · [权限目录](kylin-live/tool-catalog-status.json) · [实跑验证](kylin-live/verified.json)
