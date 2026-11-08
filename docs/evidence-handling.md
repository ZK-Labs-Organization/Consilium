# 公开实验记录处理说明

本仓库保留 T1–T6 的成功、失败和重试记录及统计报告。以下处理仅作用于新建的 Consilium 提交副本；原 ThreshCore 工作区的实验文件未修改。

- 两份 `private_role_token.txt` 含测试角色令牌，未纳入 Git。
- 两份 `fixture.env` 含本机故障注入环境值，未纳入 Git。
- `competition/aios-multiagent/validation_20261107/T4_role_acl/kernel_8005.err.log` 中的一种测试令牌替换为 `[REDACTED_ROLE_TOKEN]`。原文件 SHA-256：`91FCCD52794855D0D2DA055D38AE44E2C8052383A9C0845BA5729D60A8698955`；公开副本 SHA-256：`D66025CB7C8666126CA77BE503699DE25382743FCDB2FB0E668FC88756B64631`。

该日志的字节哈希与原始记录不同，因此不能拿公开副本冒充原始字节证据。报告中的耗时、结果、失败数和重试数没有因此重算或改写。其余公开记录保留测试环境路径与随机测试账号标识，便于对应运行现场；它们不是可用的认证凭据。
