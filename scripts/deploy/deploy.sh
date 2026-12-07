#!/usr/bin/env bash
# 构建 Consilium 现场取证所用的 ThreshCore 后端 Jar。
# 用法：bash scripts/deploy/deploy.sh
# DEPLOY_OUT 指定产物目录，SKIP_TESTS=0 执行 Maven 测试。

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

OUT="${DEPLOY_OUT:-$ROOT/deploy/release}"
# PROD_BUILD=1 或 KYLIN_PROD_BUILD=1 时强制跑测试
if [[ "${PROD_BUILD:-0}" == "1" || "${KYLIN_PROD_BUILD:-0}" == "1" ]]; then
  SKIP_TESTS=0
else
  SKIP_TESTS="${SKIP_TESTS:-1}"
fi

need_cmd() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "错误: 未找到命令「$1」，请先安装并加入 PATH。" >&2
    exit 1
  fi
}

echo "构建 Linux 取证后端，输出目录: $OUT"
need_cmd mvn
if [[ "$SKIP_TESTS" == "0" ]]; then
  mvn -q package
else
  mvn -q -DskipTests package
fi

mkdir -p "$OUT"
MAIN_JAR=""
shopt -s nullglob
for f in "$ROOT"/target/award-log-*.jar; do
  case "$f" in
    *-sources.jar|*-javadoc.jar) continue ;;
    *) MAIN_JAR="$f"; break ;;
  esac
done
shopt -u nullglob
if [[ -z "$MAIN_JAR" || ! -f "$MAIN_JAR" ]]; then
  echo "错误: 未在 target/ 下找到 award-log-*.jar，请确认 mvn package 已成功。" >&2
  exit 1
fi
cp -f "$MAIN_JAR" "$OUT/award-log.jar"
echo "已复制: $(basename "$MAIN_JAR") -> $OUT/award-log.jar"

cat > "$OUT/README-DEPLOY.txt" << 'EOF'
ThreshCore (award-log) 部署说明
================================

1) 启动后端（需已配置 MariaDB 等，见 application.yml / 环境变量）

   java -jar award-log.jar

   默认端口 8088，上下文路径 /award-log
   生产建议: java -jar -Dspring.profiles.active=prod award-log.jar

2) Consilium 工作台
   在 Consilium 仓库按 competition/aios-multiagent/DEMO_RUNBOOK.md 启动 Python 工作台。
   现场取证连接本服务的 /award-log API。

EOF

echo ""
echo "完成。产物:"
ls -la "$OUT" || true
echo "======== 结束 ========"
