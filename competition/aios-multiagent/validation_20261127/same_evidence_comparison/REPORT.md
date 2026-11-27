# 单智能体与四智能体同证据对照

## 要回答的问题

当一个智能体也能读到磁盘、日志、服务和策略四份证据时，它能否得出和四智能体工作流一样的诊断？之前的角色访问控制实验验证了部署中的取证权限，本次直接向单智能体提供这些证据，用来测量证据已经齐备后的分析结果。

## 实验设置

- 两份新样本都在提交 `a22233f` 冻结。库存导出样本包含上一次磁盘告警与本次配置访问失败。图像缓存样本的挂载点、采样窗口和历史服务错误无法构成同一故障链。这两个样本分别属于代码已有的诊断类别。
- 两组使用同一只读 AIOS Kernel 和本地 `qwen2.5:7b`，温度为 0，同一场景使用相同的 E1–E4 载荷及描述。样本真值进入评分器，提示词使用证据和预定义输出类别。
- 单智能体使用同一模型身份进行初诊和自审，每次可见 E1–E4。四智能体使用当前产品流程，四角色分别分析，随后依次双向复核，应用层校验证据关系并汇总。单智能体有两次模型调用，四智能体通常有七次及可能的校验重试，两者的提示词、编排和校验存在差异。
- 每个样本先预热两种模式各一次，再交替执行五组正式配对。共同评分分别看最终根因与证据充足性，以及三项复核结论、引用、冲突和写授权。审计全项分使用精确引用集合作为接口要求。另单独检查是否覆盖必需引用，以识别多引有效证据造成的格式扣分。
- 计时涵盖分析流程和本次角色注册。此实验适用于这两类样本上的完整流程比较。赛题 20% 指标使用同一四智能体流程的串行与并发表现，见 [30 组串并行基准](../cross_scenario_df4da4e/REPORT.md)。

## 结果

| 新样本 | 单智能体诊断正确 | 四智能体诊断正确 | 单智能体审计全项通过 | 四智能体审计全项通过 | 单智能体 / 四智能体中位耗时 |
|---|---:|---:|---:|---:|---:|
| 图像缓存，证据无法关联 | 0/5 | 5/5 | 0/5 | 5/5 | 7.232 / 19.808 秒 |
| 库存导出，配置权限故障 | 5/5 | 5/5 | 0/5 | 1/5 | 6.944 / 17.770 秒 |
| 合计 | 5/10 | 10/10 | 0/10 | 6/10 | — |

两组共 20 次正式运行均完成并保持只读。单智能体每轮调用模型 2 次，四智能体每轮调用 7–8 次并留下 6 条会诊消息。两种方式的权衡体现在耗时和诊断可靠性。

**图像缓存样本。** 单智能体五次都把历史 EACCES 判作已确认的当前根因，且漏掉了挂载、时间和路径冲突。四智能体五次都标明冲突并保留待人工复核的结论。两组在该样本的必需证据引用覆盖率均为 5/5，结论差异来自冲突识别。[图像缓存逐轮汇总](results/image_cache_unlinked_signals_001/summary.json)

**库存导出样本。** 两种方式均指出样本中的本次导出因配置读取失败而中止。单智能体五次都把历史磁盘事件列入当前因果判断，最终引用只含 E2、E3。四智能体正确复核了日志与服务的权限错误，也覆盖了 E1–E4。但磁盘与日志的第一轮复核有四次声称挂载或时间窗冲突，现有 E2 没有给出对照所需的挂载与成对采样窗口。这四次根因正确，审计全项未通过。[库存导出逐轮汇总](results/inventory_export_permissions_001/summary.json)

答辩可据此说明，单智能体能完成根因明确的任务。对于需要判断多份信号能否关联的样本，四智能体加上证据校验能减少把历史错误认作当前根因的情况。这个结论来自两种流程的组合效果。样本覆盖两种既有类别，初诊、自审、角色复核、调用预算和确定性校验均可能影响结果。

本次运行环境为 Ubuntu 22.04 WSL2，Ollama 0.40.16，模型实际观察窗口为 4096。实验 Kernel 8005 已停止，工作台 Kernel 8004 仍为只读且启用角色 ACL。[版本及样本哈希](results/manifest.json) · [机器可读结果](results/summary.json)

## 复现

在仓库根目录、已有 AIOS 和 Ollama 的 Linux 环境中，先确保 8005 端口空闲。以下命令启动一个独立只读 Kernel，并使用同一个临时角色注册令牌运行实验。在 Windows 创建的工作树上，从 PowerShell 运行 `git rev-parse HEAD`，把结果赋给下面的 `commit`。

```bash
project=competition/aios-multiagent
suite="$project/validation_20261127/same_evidence_comparison"
commit=$(git rev-parse HEAD)
out=$(mktemp -d)
export AIOS_OLLAMA_HOST_OVERRIDE=http://127.0.0.1:11435
# Windows 宿主运行 Ollama 时，改为 WSL 可达的宿主网关地址。
export AIOS_ROLE_REGISTRATION_TOKEN=$("$HOME/aios-minimal/.venv/bin/python" -c 'import secrets; print(secrets.token_urlsafe(32))')
AIOS_INTEGRATION_PORT=8005 AIOS_RUN_DIR="$out/kernel" \
  bash "$project/integration/start_kernel_validation.sh" &
kernel_pid=$!
trap 'kill "$kernel_pid" 2>/dev/null || true' EXIT
for attempt in $(seq 1 30); do
  curl -fsS http://127.0.0.1:8005/integration/status && break
  sleep 1
done
"$HOME/aios-minimal/.venv/bin/python" "$suite/compare.py" \
  --kernel http://127.0.0.1:8005 --pairs 5 \
  --runtime-git-commit "$commit" --output-dir "$out/results"
```

在运行终端退出时停止本次 Kernel。每轮结果和汇总保存在 `results`，运行清单记录模型摘要、Kernel 身份及源代码和 fixture 文件哈希。
