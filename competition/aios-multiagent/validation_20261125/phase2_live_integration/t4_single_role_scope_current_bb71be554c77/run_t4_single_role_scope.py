from __future__ import annotations
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import requests

RUN_ID = "bb71be554c77"
REPOS = list(Path("/mnt/d").glob("*/53011976*/Consilium-aios-repro-review"))
if len(REPOS) != 1:
    raise RuntimeError(f"expected one repository, found {len(REPOS)}")
REPO = REPOS[0]
PHASE = REPO / "competition/aios-multiagent/validation_20261125/phase2_live_integration"
EVIDENCE = PHASE / f"t4_single_role_scope_current_{RUN_ID}"
HELPER_PATH = PHASE / "t3_backend_fault_b3c081424b78/run_t3_backend.py"
INTEGRATION = REPO / "competition/aios-multiagent/integration"
if not EVIDENCE.is_dir() or any(p.name != "run_t4_single_role_scope.py" for p in EVIDENCE.iterdir()):
    raise RuntimeError("evidence directory is not fresh")
if not HELPER_PATH.is_file():
    raise RuntimeError("owned Kernel lifecycle helper is missing")

sys.path.insert(0, str(HELPER_PATH.parent))
sys.path.insert(0, str(INTEGRATION))
import run_t3_backend as helper
import t4_access_control

KERNEL_DIR = EVIDENCE / "kernel_8005"
T4_DIR = EVIDENCE / "t4"
for p in (KERNEL_DIR, T4_DIR):
    if p.exists():
        raise RuntimeError(f"refusing to reuse existing output directory: {p}")
KERNEL_DIR.mkdir()
T4_DIR.mkdir()

source_pid, env = helper.source_kernel()
source_status = requests.get("http://127.0.0.1:8004/integration/status", timeout=5).json()
if (source_status.get("write_enabled") is not False
        or source_status.get("role_acl_enabled") is not True
        or source_status.get("backend") != helper.BACKEND):
    raise RuntimeError("source Kernel is not the expected isolated read-only instance")
with socket.socket() as probe:
    if probe.connect_ex(("127.0.0.1", 8005)) == 0:
        raise RuntimeError("port 8005 is occupied")
model_endpoint = source_status.get("model_endpoint")
env.update({
    "AIOS_ROOT": str(helper.AIOS_ROOT),
    "AIOS_PYTHON": str(helper.AIOS_PYTHON),
    "AIOS_SOURCE_DIR": str(helper.AIOS_SOURCE),
    "AIOS_RUN_DIR": str(KERNEL_DIR),
    "AIOS_INTEGRATION_PORT": "8005",
    "AIOS_OLLAMA_HOST_OVERRIDE": model_endpoint,
    "THRESHCORE_INTEGRATION_BASE": helper.BACKEND,
    "THRESHCORE_LINUX_MODE": "1",
    "THRESHCORE_FIXTURE_ROOT": "/home/dministrator/threshcore-consiliumaudit1125/fixtures",
    "PYTHONPATH": os.pathsep.join((str(INTEGRATION), str(helper.AIOS_SOURCE),
                                   str(helper.AIOS_ROOT / "src/Cerebrum"),
                                   env.get("PYTHONPATH", ""))),
})
config = {
    "run_id": RUN_ID,
    "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    "source_kernel_pid": source_pid,
    "kernel_sha256": source_status.get("code_sha256"),
    "kernel_url": "http://127.0.0.1:8005",
    "backend": helper.BACKEND,
    "backend_schema": "threshcore_consiliumaudit1125",
    "model": "qwen2.5:7b",
    "write_enabled": False,
    "role_acl_enabled": True,
    "credential_handling": "registration token inherited in process memory; no credential value persisted",
}
(EVIDENCE / "runtime-config.json").write_text(
    json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

env_token = env["AIOS_ROLE_REGISTRATION_TOKEN"]
os.environ["AIOS_ROLE_REGISTRATION_TOKEN"] = env_token
proc = None
log = None
result = None
try:
    log = (KERNEL_DIR / "kernel-launch.log").open("w", encoding="utf-8")
    proc = subprocess.Popen(["bash", str(INTEGRATION / "start_kernel_validation.sh")],
                            cwd=INTEGRATION, env=env, stdout=log, stderr=subprocess.STDOUT,
                            start_new_session=True)
    identity = helper.wait_kernel("http://127.0.0.1:8005", proc, source_status.get("code_sha256"))
    config["fixture_kernel_pid"] = proc.pid
    config["actions"] = identity.get("actions")
    config["role_action_allowlist"] = identity.get("role_action_allowlist")
    (EVIDENCE / "runtime-config.json").write_text(
        json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    result = t4_access_control.run("http://127.0.0.1:8005", T4_DIR)
    required = {"disk", "log", "service", "policy"}
    allowlist = identity.get("role_action_allowlist", {})
    covers = {role: required.issubset(set(actions)) for role, actions in allowlist.items()}
    scope_summary = {
        "run_id": RUN_ID,
        "kernel_sha256": identity.get("code_sha256"),
        "required_evidence_actions": sorted(required),
        "role_action_allowlist": allowlist,
        "single_role_covers_all_required_actions": covers,
        "any_single_role_covers_all_required_actions": any(covers.values()),
        "representative_cross_role_denials": {
            role: details.get("http_status")
            for role, details in result.get("denied_cases", {}).items()
        },
        "backend_tool_entries_for_denied_actions": result.get("audit", {}).get(
            "backend_tool_enter_for_denied_actions", []),
        "t4_status": result.get("status"),
    }
    (EVIDENCE / "single-role-scope-summary.json").write_text(
        json.dumps(scope_summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (EVIDENCE / "git-identity.txt").write_text(
        "bb71be554c77766287afbce2e78910c323f64176\n", encoding="ascii")
    assert result.get("status") == "passed", "Kernel ACL control failed"
    assert not scope_summary["any_single_role_covers_all_required_actions"], (
        "one role unexpectedly has all required evidence actions")
    assert all(code == 403 for code in scope_summary["representative_cross_role_denials"].values())
    assert not scope_summary["backend_tool_entries_for_denied_actions"]
    print(json.dumps({"status": result["status"], "t4_record": result["record"],
                      "single_role_covers_all": scope_summary["any_single_role_covers_all_required_actions"],
                      "denied": scope_summary["representative_cross_role_denials"],
                      "backend_entries_for_denied": 0}, ensure_ascii=False), flush=True)
finally:
    if proc is not None:
        helper.stop_owned(proc, KERNEL_DIR)
    if log is not None:
        log.close()
    env.pop("AIOS_ROLE_REGISTRATION_TOKEN", None)
    env.pop("THRESHCORE_INTEGRATION_PASSWORD", None)
    os.environ.pop("AIOS_ROLE_REGISTRATION_TOKEN", None)
