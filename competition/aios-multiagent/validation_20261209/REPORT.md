# 2026-12-09 整体回归

本轮源码为本地 Consilium 提交 2e7e6f1。Windows 执行完整 mvn -B verify，WSL2 执行现有 Python unittest，工作台执行 JavaScript 语法检查。麒麟工具来自已部署 Java 制品 ca7d885626836328424856ec8f721cfcdffc36acae39c6ebc03fd71fead39dfd，AIOS 和模型分别在 WSL2 与 Windows。

| 检查 | 结果 |
|---|---|
| Maven verify | 1,287 项，1,278 通过、9 跳过，0 失败、0 错误 |
| JaCoCo 指令覆盖率 | 153,393 covered / 189,662 total，80.88%，通过门禁 |
| Python 集成与工具 | 39 + 9 + 3 + 3，共 54 项通过 |
| 工作台 JavaScript | node --check 通过 |
| 麒麟工作台 API 三类冒烟 | 3/3，通过普通账号登录和工具预检，每例审计下载与 API 结果一致 |

双路径故障确认两个实际阻断对象，健康 sshd 服务无根因误报，失败但证据不足的临时服务保留人工复核。现场使用已有路径证据校验，新加入的离线后置校验仍处于冻结观测范围。

九项跳过由八项 Linux 平台条件用例与一项需要 DB_PASSWORD 环境变量的自检组成，详见 regression.json。Windows 全量回归不替代 Linux 平台用例的独立执行。

本轮使用三类冒烟检查实际入口，未新增性能批次。Maven 总耗时 2 分 51 秒。测试日志位于本机临时目录 caward-kylin/overall-20261209-maven.log，完整 JUnit XML 和 JaCoCo 报告位于当前工作树 target 目录。

Maven 测试额外生成了一个含空 owner.lock 的未跟踪检查点目录。自动审批拒绝了递归清理，目录保留在本地，未纳入提交。
