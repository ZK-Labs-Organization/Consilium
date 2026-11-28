# Consilium 留出复验

本批覆盖 12 例独立的合成事件实例，双根因、证据冲突、服务权限、无故障各 3 例。它沿用现有评测支持的故障类别和输出契约，每例拥有独立的事件、证据与标签。现有规则对这些类别的覆盖程度与真实后端、公开集分开呈现。

- `inputs.json` 包含证据、描述与输出字段契约，由四角色场景运行器使用。推理阶段不加载 `answers.json`。
- `answers.json` 保存独立答案及逐角色复核要求，由评分步骤读取。双根因沿用现有评测器的历史原因代码，其中服务名是稳定标签的一部分。
- `manifest.json` 固定输入与答案哈希、案例总数、四个代表场景和验收阈值。预测完成标记记录全部逐例输出的哈希，评分在此之后执行。
- 完整通过须满足原场景评分器对事实、证据引用、双向复核、根因及审批边界的要求，同时核对最终证据质量标签。内部目标为 12 例中至少 10 例完整通过，且 3 例无故障均完整通过、无误报。
- 代表场景对照的三种模式共用综合判断提示、模型、输出契约和评分。单角色读取全部原始证据，四角色独立模式读取同一批四个初始报告，复核模式在这批报告上增加三组复核结果。这组比较只衡量不同输入对最终判断的影响，完整四角色工作流以独立主评分呈现。

## 运行

从仓库根目录使用 WSL。提前准备支持冻结模型摘要的隔离 Ollama，以及可用的 AIOS Python 环境。Kernel 使用 8005，输入为固定证据，且禁用写操作。先用既有开发集样本检查环境，再冻结受测提交后启动留出复验。

```bash
export AIOS_OLLAMA_HOST_OVERRIDE="http://$(ip route show default | awk 'NR==1 {print $3}'):11435"
project=competition/aios-multiagent
commit=$(git rev-parse HEAD)
bash "$project/validation_20261129/holdout/run.sh" dev "$HOME/consilium-dev-smoke" "$commit"
bash "$project/validation_20261129/holdout/run.sh" holdout "$HOME/consilium-holdout-run" "$commit"
```

两次运行使用未创建过的输出目录。若 WSL 无法解析 Windows worktree 的引用，使用 Windows Git 提供的完整提交。查看 `replay/run-identity.json`、逐例预测、`prediction-complete.json` 和 `score.json`。
