# Consilium 运行时

这里是比赛工作流的实际实现：`agents.py` 管理四个角色，`workflow.py` 管理任务依赖与能力分配，`live_workflow.py` 执行 Linux 只读取证与双向复核，`kernel.py` 提供 AIOS Kernel 入口，`role_access.py` 限制角色可调用的工具 action，`adapter/` 连接 ThreshCore 取证接口。

`competition/aios-multiagent/integration/` 下同名的短文件只是旧实验脚本的兼容入口；新代码应直接修改本目录。完整启动与复现仍由 `competition/aios-multiagent/scripts/repro.sh` 管理。历史运行记录和阶段报告保留在原目录，不随代码移动。
