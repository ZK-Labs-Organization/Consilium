#!/usr/bin/env bash
# Run serial/team evidence with a dedicated read-only Kernel and a fresh output tree.
set -euo pipefail
[[ $# -eq 2 ]] || { echo 'usage: run.sh OUTPUT_DIR SOURCE_COMMIT' >&2; exit 2; }
: "${AIOS_OLLAMA_HOST_OVERRIDE:?set the local Ollama HTTP endpoint}"
[[ $2 =~ ^[a-f0-9]{40}$ ]] || { echo 'source commit must be a 40-digit hash' >&2; exit 2; }

here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
project="$(cd -- "$here/../.." && pwd)"
model_python="${AIOS_PYTHON:-${AIOS_ROOT:-$HOME/aios-minimal}/.venv/bin/python}"
kernel_url="http://127.0.0.1:8005"
output="$(realpath -m -- "$1")"
actual_commit="$(git -C "$project" rev-parse HEAD)"
[[ "$actual_commit" == "$2" ]] || { echo 'source commit does not match the checked-out HEAD' >&2; exit 2; }
"${model_python}" -c 'import socket; s=socket.socket(); assert s.connect_ex(("127.0.0.1", 8005)) != 0, "port 8005 is busy"'
mkdir -- "$output"
printf '%s\n' "$2" > "$output/git-identity.txt"

export AIOS_ROLE_REGISTRATION_TOKEN
AIOS_ROLE_REGISTRATION_TOKEN="$("$model_python" -c 'import secrets; print(secrets.token_urlsafe(32))')"
unset THRESHCORE_INTEGRATION_USERNAME THRESHCORE_INTEGRATION_PASSWORD
export THRESHCORE_INTEGRATION_BASE=http://127.0.0.1:18088/award-log
AIOS_INTEGRATION_PORT=8005 AIOS_RUN_DIR="$output/kernel" \
  bash "$project/integration/start_kernel_validation.sh" > "$output/kernel-launch.log" 2>&1 &
kernel_pid=$!
cleanup() {
  kill "$kernel_pid" 2>/dev/null || true
  wait "$kernel_pid" 2>/dev/null || true
}
trap cleanup EXIT
for attempt in $(seq 1 50); do
  kill -0 "$kernel_pid"
  if curl -fsS --max-time 2 "$kernel_url/integration/status" > "$output/kernel-identity.json" 2>/dev/null; then
    break
  fi
  sleep 1
done
[[ -s "$output/kernel-identity.json" ]] || { echo 'benchmark kernel unavailable' >&2; exit 1; }

compare="$here/../same_evidence_comparison/fixtures"
fixtures="$project/fixtures_v2"
bench() {
  "$model_python" "$project/tools/benchmark_scenario.py" --kernel "$kernel_url" \
    --fixture "$1" --pairs "$2" --output-dir "$output/$3" --candidate-commit "$actual_commit"
}

bench "$compare/inventory_export_permissions_001.json" 5 inventory
bench "$compare/image_cache_unlinked_signals_001.json" 3 image_cache
bench "$here/fixtures/queue_worker_partial_disk_window_001/scenario.json" 5 partial_window
bench "$fixtures/no_fault_001/scenario.json" 1 no_fault
bench "$fixtures/service_permission_001/scenario.json" 1 service_permission
bench "$fixtures/service_permission_holdout_001/scenario.json" 5 permission_holdout
bench "$fixtures/dual_cause_pressure_001/scenario.json" 10 dual_cause
