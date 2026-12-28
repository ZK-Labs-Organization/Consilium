#!/usr/bin/env bash
set -Eeuo pipefail
umask 022

RUN_ID=6b68e98c1d26
BASE=/home/dministrator/threshcore-consiliumaudit1125/logs
MOUNT="$BASE/threshcore-t3-$RUN_ID"
UNIT="tc_t3_$RUN_ID.service"
TMP_ROOT="/tmp/threshcore-t3-$RUN_ID"
shopt -s nullglob
REPO_CANDIDATES=(/mnt/d/*/53011976*/Consilium-aios-repro-review)
[[ "${#REPO_CANDIDATES[@]}" -eq 1 ]]
REPO="${REPO_CANDIDATES[0]}"
EVIDENCE="$REPO/competition/aios-multiagent/validation_20261125/phase2_live_integration/t3_backend_fault_current_$RUN_ID"
RUNNER="$REPO/competition/aios-multiagent/validation_20261125/phase2_live_integration/t3_backend_fault_b3c081424b78/run_t3_backend.py"
FIXTURE_ROOT="$REPO/competition/aios-multiagent/fixtures_v2/dual_cause_pressure_001/scenario.json"

test -f "$RUNNER"
test -f "$FIXTURE_ROOT"
test -d "$EVIDENCE"
test -w "$EVIDENCE"
test -z "$(find "$EVIDENCE" -mindepth 1 -maxdepth 1 ! -name rerun_t3_candidate.sh -print -quit)"
test ! -e "$MOUNT"
! mountpoint -q "$MOUNT"
test ! -e "$TMP_ROOT"
if systemctl is-active --quiet "$UNIT"; then
  echo "refusing to reuse active transient unit"
  exit 20
fi

printf "%s\n" 6b68e98ed5b7a9346768bc00984e7dc80deaaa6c > "$EVIDENCE/git-identity.txt"
sha256sum "$REPO/competition/aios-multiagent/integration/agents.py" "$REPO/competition/aios-multiagent/tools/scenario_runner.py" > "$EVIDENCE/source-hashes.txt"
printf 'run_id=%s\nmount=%s\nunit=%s\nlog=%s/logs/app.log\ntmpfs_limit=16MiB\n' "$RUN_ID" "$MOUNT" "$UNIT" "$MOUNT" > "$EVIDENCE/fixture.env"
{
  date -Is
  df -hP /
} > "$EVIDENCE/host-before.txt"

cleanup() {
  original_rc=$?
  trap - EXIT
  set +e
  if mountpoint -q "$MOUNT"; then umount "$MOUNT"; fi
  if ! mountpoint -q "$MOUNT" && [[ -d "$MOUNT" ]]; then rmdir "$MOUNT"; fi
  if [[ -f "$TMP_ROOT/worker.py" ]]; then rm -f "$TMP_ROOT/worker.py"; fi
  if [[ -d "$TMP_ROOT" ]]; then rmdir "$TMP_ROOT"; fi
  systemctl reset-failed "$UNIT" >/dev/null 2>&1
  if mountpoint -q "$MOUNT"; then mount_state=still_mounted; else mount_state=unmounted; fi
  if [[ -e "$MOUNT" ]]; then mount_dir_state=present; else mount_dir_state=removed; fi
  if [[ -e "$TMP_ROOT" ]]; then temp_state=present; else temp_state=removed; fi
  if systemctl is-failed --quiet "$UNIT"; then unit_state=failed; else unit_state=cleared; fi
  if curl -fsS --max-time 2 http://127.0.0.1:8005/integration/status >/dev/null 2>&1; then kernel_state=still_listening; else kernel_state=stopped; fi
  if [[ "$mount_state" == unmounted && "$mount_dir_state" == removed && "$temp_state" == removed && "$unit_state" == cleared && "$kernel_state" == stopped ]]; then
    cleanup_status=verified
  else
    cleanup_status=needs_review
  fi
  {
    printf 'cleanup_status=%s\n' "$cleanup_status"
    printf 'mount_state=%s\n' "$mount_state"
    printf 'mount_directory=%s\n' "$mount_dir_state"
    printf 'temporary_worker_directory=%s\n' "$temp_state"
    printf 'systemd_unit=%s\n' "$unit_state"
    printf 'kernel_8005=%s\n' "$kernel_state"
  } > "$EVIDENCE/cleanup.txt"
  {
    printf 'cleanup_status=%s\n' "$cleanup_status"
  } >> "$EVIDENCE/fixture.env"
  {
    date -Is
    df -hP /
  } > "$EVIDENCE/host-after.txt"
  exit "$original_rc"
}
trap cleanup EXIT

mkdir "$MOUNT"
mount -t tmpfs -o size=16m,mode=0755,uid=1000,gid=1000 "threshcore-t3-$RUN_ID" "$MOUNT"
mkdir "$MOUNT/logs"
LOG="$MOUNT/logs/app.log"
python3 - "$LOG" <<'PY'
from datetime import datetime
from pathlib import Path
import os
import sys
target = 16 * 1024 * 1024
line = (datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")
        + " ERROR fixture_log_growth sequence=000000 ENOSPC-test\n").encode()
block = line * 4096
written = 0
with open(sys.argv[1], "wb", buffering=0) as stream:
    while written + len(block) <= target:
        stream.write(block)
        written += len(block)
    if written < target:
        remaining = target - written
        stream.write((line * ((remaining + len(line) - 1) // len(line)))[:remaining])
    os.fsync(stream.fileno())
assert Path(sys.argv[1]).stat().st_size == target
PY
chmod 0644 "$LOG"
chown dministrator:dministrator "$LOG"
{
  date -Is
  df -B1 -P "$MOUNT"
  stat -c 'log_size_bytes=%s' "$LOG"
  sha256sum "$LOG"
} > "$EVIDENCE/fixture-df.txt"
mkdir "$TMP_ROOT"
cat > "$TMP_ROOT/worker.py" <<'PY'
import errno
import sys
path = sys.argv[1]
try:
    with open(path, "ab", buffering=0) as stream:
        stream.write(b"ENOSPC_TRIGGER\n")
except OSError as exc:
    print(f"ENOSPC_WRITE_FAILURE path={path} errno={exc.errno}", flush=True)
    if exc.errno == errno.ENOSPC:
        raise SystemExit(28)
    raise
raise SystemExit(0)
PY
chmod 0755 "$TMP_ROOT"
chmod 0644 "$TMP_ROOT/worker.py"
set +e
systemd-run --unit="$UNIT" --property=Type=oneshot --property=User=dministrator --wait --pipe /usr/bin/python3 "$TMP_ROOT/worker.py" "$LOG" > "$EVIDENCE/injection-console.txt" 2>&1
INJECTION_RC=$?
set -e
printf 'systemd_run_exit=%s\n' "$INJECTION_RC" >> "$EVIDENCE/fixture.env"
systemctl status "$UNIT" --no-pager > "$EVIDENCE/service-status.txt" 2>&1 || true
grep -q 'status=28' "$EVIDENCE/service-status.txt"
grep -q 'ENOSPC_WRITE_FAILURE' "$EVIDENCE/injection-console.txt"
{
  date -Is
  df -B1 -P "$MOUNT"
  stat -c 'log_size_bytes=%s' "$LOG"
  mountpoint "$MOUNT"
} > "$EVIDENCE/host-during.txt"
{
  date -Is
  df -hP /
} > "$EVIDENCE/host-pre-cleanup.txt"

set +e
runuser -u dministrator -- env HOME=/home/dministrator PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin /home/dministrator/aios-minimal/.venv/bin/python "$RUNNER" --run-id "$RUN_ID" --mount "$MOUNT" --unit "$UNIT" --evidence-dir "$EVIDENCE"
WORKFLOW_RC=$?
set -e
printf 'workflow_exit_code=%s\n' "$WORKFLOW_RC" >> "$EVIDENCE/fixture.env"
exit "$WORKFLOW_RC"
