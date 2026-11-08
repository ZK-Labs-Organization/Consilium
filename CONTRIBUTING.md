# 协作说明

写给队里每个人。动手之前先看完这一页。

## 以哪个仓库为准

从 2026-11-08 起，比赛相关的开发都在这个仓库（GitLab 上的 Consilium）里做。原来 ThreshCore 项目里的 `competition/aios-multiagent/` 不再更新，别两边改。

本仓库保留取证后端，不包含原 ThreshCore Web 控制台；比赛流程由 Python 命令行和运行记录复现。

## 你需要什么环境

看你要做什么：

| 要做的事 | 需要 |
|---|---|
| 改代码、跑单元测试、写文档 | 任意 Linux 或 WSL2，Python 3.10；改后端还要 JDK 17 和 Maven |
| 把整套系统跑起来 | 再加上 Ollama + qwen2.5:7b、MariaDB、AIOS；按 README 的"部署和运行"一步步来 |
| 测耗时、跑性能对比 | 有独立显卡的机器。我们只在 RTX 5060 Ti 16 GB 上测过；没有显卡能跑通，但耗时数据不能和已有结果比 |

第一次按 README 部署时，**每卡住一次就记下来**（哪一步、什么报错、怎么解决的），发到群里或者直接改 README。README 还没有在别人的机器上从头验证过，你的记录就是验证。

## 跑测试

在仓库根目录：

```bash
cd competition/aios-multiagent

# 不需要任何依赖，直接能跑
(cd tools && python3 -m unittest test_aggregate_runs test_score_scenarios test_score_t3_runs test_t5_statistics)
(cd integration && python3 -m unittest test_role_access)

# 需要先装好 AIOS 的 Python 环境（见 README 第 2 步）
(cd integration && ~/aios-minimal/.venv/bin/python -m unittest test_contracts)
```

后端：

```bash
mvn -q -f backend/pom.xml verify  # 全量测试 + 覆盖率检查（门槛 80%），时间比较长
```

提交前至少把你改到的那部分测试跑一遍。

## 分支和提交

- 不直接往 `main` 推。从 `main` 拉分支，命名 `<名字拼音>/<做什么>`，例如 `zhaowenkai/fix-eval-leak`。
- 做完发合并请求（Merge Request），至少一个队友看过再合。
- 提交信息用中文，前面加类型：

  ```text
  feat: 新功能
  fix: 修 bug
  test: 测试或实验
  docs: 文档
  chore: 杂项（配置、脚本、依赖）
  ```

  例：`fix: 评测时不再把场景描述发给模型`

- 一次提交只做一件事。改代码和跑实验分开提交。

## 实验记录的规矩

这几条是硬性的，评审看的就是这些记录可不可信：

1. `competition/aios-multiagent/validation_*/` 和 `integration/runs/` 下已有的文件**不改、不删、不覆盖**。
2. 新实验一律写到新目录（`repro.sh` 会自动建新目录，已存在就拒绝运行）。
3. 失败的运行也要提交，不能只留成功的。统计时失败和重试都算进去。
4. 实验报告里写清楚：用的哪个提交、哪台机器、什么模型配置、跑了几次。

## 现在要做的事

| 事项 | 说明 | 负责人 |
|---|---|---|
| 修评测口径 | 见下一节。修完重跑三个场景的正确性 | 【待定】 |
| 去掉临时账号注册 | `integration/kernel.py` 的 `client()` 第一次连后端会注册测试账号；改成用预先配好的只读账号，没配就直接报错退出 | 【待定】 |
| 固定上下文长度、记录源码版本 | 请求里显式传 `num_ctx`；每次运行把 git 提交号写进运行记录 | 【待定】 |
| 写盲测场景 | **必须由没看过提示词和评测代码的人写**，答案单独放，不进运行流程 | 【待定】 |
| 干净机器复现 | 照 README 从零部署一遍，记录所有卡点 | 【待定】 |
| 原生 Linux 复验 | 在非 WSL 的 Linux 上跑通，最好是赛方说的目标环境 | 【待定】 |
| 设计实现文档 | `docs/design.md`，主交付物 | 【待定】 |
| 演示视频 | | 【待定】 |

## 一定要知道的坑

**正确性评测有答案泄露。** 在 `tools/scenario_runner.py` 和 `tools/t5_runner.py` 里：

- 每个场景的 `description` 被放进了提示词的 `context`，而描述本身就写着答案（比如"服务账号读不了受保护的配置文件"）；
- `REVIEW_OPTIONS` 里每组会诊只有 3 个可选结论，正好和 3 个场景一一对应；
- 最终根因是按 `log_to_service` 选了哪个选项直接映射出来的。

所以 T2 的 100%、T5 的 80/90 不能当诊断正确率用。耗时数据不受影响。修的方向：不给模型看场景描述；可选结论改成所有场景共用的一套，并加干扰项；再用盲测场景验证。

**哪些脚本只能在开发机上跑。** `integration/` 下的 `run_*.ps1`、`start_t*.ps1`、`stop_*.ps1` 是在 Windows + WSL2 上批量跑实验用的，写死了开发机路径，留作实验过程记录。`linux_setup.py`、`linux_backend.py`、`capture_g0.py`、`demo.sh` 是 G0 阶段的旧脚本，已经被 `linux_instance.py` 和 `scripts/repro.sh` 取代。要在新机器上重跑批量实验，先改成读环境变量。

**代码版本变了。** 11-08 把主流程里写死的路径改成了环境变量（`kernel.py`、`linux_instance.py`、`start_kernel.sh`、`repro.sh` 等），所以这些文件的 SHA-256 已经和 `ENV_CHECKLIST.md`、T1–T6 实验记录里的不一样。下一轮重测后更新清单。

## 不要提交的东西

- 模型权重（`*.gguf`、`*.safetensors`）
- 带真实密码或密钥的文件：`credentials.json`、`application-local.yml`、`.env`
- `target/`、`__pycache__/`、`.venv/` 等构建产物和缓存

`.gitignore` 已经挡住了这些，但 `git add` 之前还是看一眼 `git status`。
