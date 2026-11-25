#!/usr/bin/env bash
set -Eeuo pipefail
umask 022
RUN_ID=6b68e98c1d27
LOG_ROOT=/home/dministrator/threshcore-consiliumaudit1125/logs
shopt -s nullglob
REPOS=(/mnt/d/*/53011976*/Consilium-aios-repro-review)
[[ "${#REPOS[@]}" -eq 1 ]]
REPO="${REPOS[0]}"
PHASE="$REPO/competition/aios-multiagent/validation_20261125/phase2_live_integration"
EVIDENCE="$PHASE/t3_backend_fault_current_$RUN_ID"
HOST_FIXTURE="$REPO/competition/aios-multiagent/integration/t3_host_fixture.sh"
RUNNER="$PHASE/t3_backend_fault_b3c081424b78/run_t3_backend.py"
[[ -d "$EVIDENCE" && -w "$EVIDENCE" ]]
[[ -f "$HOST_FIXTURE" && -f "$RUNNER" ]]
[[ -z "$(find "$EVIDENCE" -mindepth 1 -maxdepth 1 ! -name rerun_t3_candidate.sh -print -quit)" ]]
[[ ! -e "/home/dministrator/threshcore-consiliumaudit1125/logs/threshcore-t3-$RUN_ID" ]]
[[ ! -e "/tmp/threshcore-t3-$RUN_ID" ]]

printf '%s\n' 6b68e98ed5b7a9346768bc00984e7dc80deaaa6c > "$EVIDENCE/git-identity.txt"
sha256sum "$REPO/competition/aios-multiagent/integration/agents.py" "$REPO/competition/aios-multiagent/tools/scenario_runner.py" > "$EVIDENCE/source-hashes.txt"
CLEANED=0
cleanup_on_exit() {
  rc=$?
  trap - EXIT
  if [[ "$CLEANED" -eq 0 ]]; then
    THRESHCORE_INSTANCE_LOGS="$LOG_ROOT" bash "$HOST_FIXTURE" cleanup "$RUN_ID" "$EVIDENCE" || rc=3
  fi
  exit "$rc"
}
trap cleanup_on_exit EXIT

THRESHCORE_INSTANCE_LOGS="$LOG_ROOT" bash "$HOST_FIXTURE" inject "$RUN_ID" "$EVIDENCE"
{
  printf 'aios_kernel_sha256=e1d620227de518a5e4e6afcb2984203ba15e42743b15833f0a1f9f31351485fb\n'
  printf 'model=qwen2.5:7b\nbackend=http://127.0.0.1:8098/award-log\n'
} > "$EVIDENCE/runtime-config.txt"

set +e
runuser -u dministrator -- env HOME=/home/dministrator PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin /home/dministrator/aios-minimal/.venv/bin/python "$RUNNER" --run-id "$RUN_ID" --mount "$LOG_ROOT/threshcore-t3-$RUN_ID" --unit "tc_t3_$RUN_ID.service" --evidence-dir "$EVIDENCE"
WORKFLOW_RC=$?
set -e
printf 'workflow_exit_code=%s\n' "$WORKFLOW_RC" >> "$EVIDENCE/fixture.env"

THRESHCORE_INSTANCE_LOGS="$LOG_ROOT" bash "$HOST_FIXTURE" cleanup "$RUN_ID" "$EVIDENCE"
CLEANED=1

python3 - "$EVIDENCE/workflow-summary.json" "$EVIDENCE/cleanup.txt" <<'PY'
import json
from pathlib import Path
import sys
summary=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
cleanup=Path(sys.argv[2]).read_text(encoding="utf-8")
checks=(summary.get("workflow_status")=="passed"
        and summary.get("root_cause_chain",{}).get("status")=="supported"
        and all(summary.get("root_cause_chain",{}).get("checks",{}).values())
        and summary.get("write_authorized") is False
        and summary.get("tool_calls")==4
        and summary.get("bidirectional_messages")==6
        and "cleanup_status=verified" in cleanup)
print("candidate_t3_acceptance", "passed" if checks else "failed")
if not checks:
    print(json.dumps(summary,ensure_ascii=False))
    raise SystemExit(2)
PY
[[ "$WORKFLOW_RC" -eq 0 ]]
