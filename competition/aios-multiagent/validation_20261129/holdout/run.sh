#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 3 || ( "$1" != dev && "$1" != holdout ) ]]; then
  echo 'usage: run.sh {dev|holdout} NEW_OUTPUT_DIR SOURCE_COMMIT' >&2
  exit 2
fi
: "${AIOS_OLLAMA_HOST_OVERRIDE:?set the isolated WSL Ollama endpoint}"
here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
project="$(cd -- "$here/../.." && pwd)"
python="${AIOS_PYTHON:-${AIOS_ROOT:-$HOME/aios-minimal}/.venv/bin/python}"
out="$(realpath -m -- "$2")"
kernel="http://127.0.0.1:8005"
"$python" -c 'import socket; s=socket.socket(); assert s.connect_ex(("127.0.0.1", 8005)) != 0, "port 8005 is busy"'
mkdir -- "$out"
export AIOS_ROLE_REGISTRATION_TOKEN
AIOS_ROLE_REGISTRATION_TOKEN="$("$python" -c 'import secrets; print(secrets.token_urlsafe(32))')"
unset THRESHCORE_INTEGRATION_USERNAME THRESHCORE_INTEGRATION_PASSWORD
export THRESHCORE_INTEGRATION_BASE=http://127.0.0.1:18088/award-log
AIOS_INTEGRATION_PORT=8005 AIOS_RUN_DIR="$out/kernel" \
  bash "$project/integration/start_kernel_validation.sh" > "$out/kernel-launch.log" 2>&1 &
kernel_pid=$!
cleanup() {
  kill "$kernel_pid" 2>/dev/null || true
  wait "$kernel_pid" 2>/dev/null || true
}
trap cleanup EXIT
for _ in $(seq 1 50); do
  kill -0 "$kernel_pid"
  if curl -fsS --max-time 2 "$kernel/integration/status" > "$out/kernel-identity.json" 2>/dev/null; then
    break
  fi
  sleep 1
done
[[ -s "$out/kernel-identity.json" ]] || { echo 'benchmark Kernel unavailable' >&2; exit 1; }

if [[ "$1" == dev ]]; then
  "$python" "$project/tools/scenario_runner.py" --kernel "$kernel" --workers 4 \
    --fixture "$project/fixtures_v2/service_permission_001/scenario.json" --output-dir "$out/dev"
else
  "$python" "$project/tools/holdout_replay.py" predict --kernel "$kernel" --commit "$3" \
    --workers 4 --compare --out "$out/replay"
  "$python" "$project/tools/holdout_replay.py" score --out "$out/replay"
fi
