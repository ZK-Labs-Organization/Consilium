# 比赛取证后端：隔离 Linux 实例

本页只描述 Consilium 四智能体流程使用的 ThreshCore **后端取证实例**。比赛运行不使用原 ThreshCore Web 控制台，也不使用原项目的全栈发布脚本。已实测的环境是 Ubuntu 22.04（WSL2）；原生 Linux、麒麟和 LoongArch 尚未按本流程验收。

## 前提

- JDK 17、Maven、MariaDB 已安装，MariaDB 服务可用。
- 在仓库根目录执行以下命令。Java 项目位于 `backend/`；`linux_instance.py` 的 `provision` 阶段需要本机数据库管理员权限；`start` 和 `stop` 必须以普通用户执行。
- 只在隔离测试环境使用。建实例会创建数据库、数据库账号、测试日志及策略文件；当前 Kernel 首次访问后端还会在测试库注册临时账号。业务取证流程不调用写工具，但现在不能称为“零数据库写入”。

## 构建与建实例

```bash
sudo apt install -y openjdk-17-jdk maven mariadb-server
sudo systemctl start mariadb

# 仓库根目录；生成 backend/target/award-log-g1.jar
mvn -q -f backend/pom.xml -DskipTests -Daward.build.finalName=award-log-g1 package

# 首次使用一个全新的实例名；--fresh 会拒绝覆盖已有数据库或目录
sudo python3 competition/aios-multiagent/integration/linux_instance.py provision \
  --name demo --port 8091 --fresh

# 普通用户启动
python3 competition/aios-multiagent/integration/linux_instance.py start \
  --name demo --port 8091
```

实例默认位于 `~/threshcore-demo/`；服务地址是 `http://127.0.0.1:8091/award-log`，日志是 `~/threshcore-demo/logs/backend.log`。`provision` 会为该实例配置单独的数据库和只读取证路径策略。若普通运行用户需要显式指定，设置 `THRESHCORE_RUN_USER`；不能设为 root。

## 接上 AIOS 工作流

先按仓库 [README 的 AIOS/Cerebrum 步骤](../README.md#2-aios-和-cerebrum) 准备固定版本和 `config.yaml`，并确保 Ollama 的 `qwen2.5:7b` 可从 Linux 环境访问。模型权重不在仓库中。

```bash
export AIOS_OLLAMA_HOST_OVERRIDE=http://<Ollama服务地址>:11434
export THRESHCORE_INTEGRATION_BASE=http://127.0.0.1:8091/award-log
export THRESHCORE_LOG_PATH="$HOME/threshcore-demo/logs/backend.log"
export THRESHCORE_FIXTURE_ROOT="$HOME/threshcore-demo"

bash competition/aios-multiagent/scripts/repro.sh --preflight
bash competition/aios-multiagent/scripts/repro.sh run
```

`repro.sh` 每次创建新的证据目录，拒绝覆盖旧目录；完整运行会启动临时 Kernel、执行四智能体取证与复核，并清理它自己启动的 Kernel。原始运行记录和失败样本保持原路径不变。运行细节及当前限制见 [比赛 README](../competition/aios-multiagent/README.md) 和 [T1–T6 报告](../competition/aios-multiagent/validation_20261107/REPORT_2026-11-07.md)。

## 停止与检查

```bash
python3 competition/aios-multiagent/integration/linux_instance.py stop \
  --name demo --port 8091

# 后端全量单元测试和覆盖率门槛
mvn -q -f backend/pom.xml verify
```

`stop` 仅停止该实例的后端进程，不删除数据库、测试目录或已有证据。需要重新建实例时使用新的实例名；不要对有记录的实例重复执行 `--fresh`。
