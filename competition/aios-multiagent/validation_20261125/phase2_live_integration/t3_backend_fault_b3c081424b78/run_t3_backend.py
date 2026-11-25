#!/usr/bin/env python3
"""Run the bounded T3 fixture through a dedicated, read-only AIOS Kernel."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time

import requests


AIOS_ROOT = Path.home() / "aios-minimal"
AIOS_PYTHON = AIOS_ROOT / ".venv/bin/python"
AIOS_SOURCE = AIOS_ROOT / "src/AIOS"
INTEGRATION = Path(__file__).resolve().parents[3] / "integration"
BACKEND = "http://127.0.0.1:8098/award-log"
BASE_PORT = 8004
FIXTURE_ROOT = Path("/home/dministrator/threshcore-consiliumaudit1125/logs")


def process_env(pid: int) -> dict[str, str]:
    raw = (Path("/proc") / str(pid) / "environ").read_bytes()
    return dict(item.decode().split("=", 1) for item in raw.split(bytes([0])) if b"=" in item)


def source_kernel() -> tuple[int, dict[str, str]]:
    matches = []
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            args = [item for item in (proc / "cmdline").read_bytes().decode(errors="replace").split("\0") if item]
            if ("kernel:app" not in args or "--port" not in args
                    or args[args.index("--port") + 1] != str(BASE_PORT)
                    or Path(os.readlink(proc / "cwd")) != AIOS_SOURCE):
                continue
            env = process_env(int(proc.name))
            if (env.get("AIOS_INTEGRATION_PORT") == str(BASE_PORT)
                    and env.get("THRESHCORE_INTEGRATION_BASE") == BACKEND
                    and env.get("AIOS_ROLE_REGISTRATION_TOKEN")
                    and env.get("THRESHCORE_INTEGRATION_USERNAME")
                    and env.get("THRESHCORE_INTEGRATION_PASSWORD")):
                matches.append((int(proc.name), env))
        except (OSError, IndexError, ValueError, PermissionError):
            continue
    if len(matches) != 1:
        raise RuntimeError(f"expected exactly one owned integration Kernel on {BASE_PORT}, found {len(matches)}")
    return matches[0]


def wait_kernel(url: str, proc: subprocess.Popen, expected_sha: str) -> dict:
    deadline = time.monotonic() + 60
    last_error = "not ready"
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"fixture Kernel exited during startup with code {proc.returncode}")
        try:
            response = requests.get(url + "/integration/status", timeout=3)
            response.raise_for_status()
            status = response.json()
            if (status.get("kernel") == "AIOS" and status.get("code_sha256") == expected_sha
                    and status.get("backend") == BACKEND and status.get("write_enabled") is False
                    and status.get("role_acl_enabled") is True and "service_fixture" in status.get("actions", [])):
                return status
            last_error = "unexpected fixture Kernel configuration"
        except Exception as exc:
            last_error = type(exc).__name__
        time.sleep(1)
    raise RuntimeError("fixture Kernel did not become ready: " + last_error)


def stop_owned(proc: subprocess.Popen, kernel_dir: Path) -> None:
    if proc.poll() is not None:
        return
    proc_path = Path("/proc") / str(proc.pid)
    if not proc_path.exists():
        return
    args = [item for item in proc_path.joinpath("cmdline").read_bytes().decode(errors="replace").split("\0") if item]
    env = process_env(proc.pid)
    cwd = Path(os.readlink(proc_path / "cwd"))
    if ("kernel:app" not in args or "--port" not in args or args[args.index("--port") + 1] != "8005"
            or cwd != AIOS_SOURCE or env.get("AIOS_RUN_DIR") != str(kernel_dir)
            or env.get("THRESHCORE_INTEGRATION_BASE") != BACKEND):
        raise RuntimeError("fixture Kernel ownership check failed; refusing to stop it")
    os.killpg(proc.pid, signal.SIGTERM)
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(timeout=5)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--mount", required=True)
    parser.add_argument("--unit", required=True)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    args = parser.parse_args()

    if (len(args.run_id) != 12 or any(c not in "0123456789abcdef" for c in args.run_id)
            or args.mount != str(FIXTURE_ROOT / f"threshcore-t3-{args.run_id}")
            or args.unit != f"tc_t3_{args.run_id}.service"):
        raise RuntimeError("run id, mount or unit does not match the owned T3 fixture")
    evidence_dir = args.evidence_dir.resolve()
    kernel_dir = evidence_dir / "kernel"
    workflow_dir = evidence_dir / "workflow"
    if kernel_dir.exists() or workflow_dir.exists():
        raise RuntimeError("refusing to reuse existing Kernel or workflow evidence directories")
    kernel_dir.mkdir(parents=True)
    workflow_dir.mkdir(parents=True)

    source_pid, env = source_kernel()
    source_status = requests.get(f"http://127.0.0.1:{BASE_PORT}/integration/status", timeout=5).json()
    if (source_status.get("backend") != BACKEND or source_status.get("write_enabled") is not False
            or source_status.get("role_acl_enabled") is not True):
        raise RuntimeError("source Kernel is not the expected isolated read-only instance")
    model_endpoint = source_status.get("model_endpoint")
    tags = requests.get(model_endpoint.rstrip("/") + "/api/tags", timeout=5)
    tags.raise_for_status()
    if "qwen2.5:7b" not in {item.get("name") for item in tags.json().get("models", [])}:
        raise RuntimeError("configured local model endpoint does not expose qwen2.5:7b")
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 8005)) == 0:
            raise RuntimeError("refusing to reuse occupied validation Kernel port 8005")

    env.update({
        "AIOS_ROOT": str(AIOS_ROOT),
        "AIOS_PYTHON": str(AIOS_PYTHON),
        "AIOS_SOURCE_DIR": str(AIOS_SOURCE),
        "AIOS_RUN_DIR": str(kernel_dir),
        "AIOS_INTEGRATION_PORT": "8005",
        "AIOS_OLLAMA_HOST_OVERRIDE": model_endpoint,
        "THRESHCORE_INTEGRATION_BASE": BACKEND,
        "THRESHCORE_LINUX_MODE": "1",
        "THRESHCORE_LOG_PATH": args.mount + "/logs/app.log",
        "THRESHCORE_FIXTURE_ROOT": "/home/dministrator/threshcore-consiliumaudit1125/fixtures",
        "PYTHONPATH": os.pathsep.join((str(INTEGRATION), str(AIOS_SOURCE),
                                         str(AIOS_ROOT / "src/Cerebrum"), env.get("PYTHONPATH", ""))),
    })
    config = {
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source_kernel_pid": source_pid,
        "source_kernel_sha256": source_status.get("code_sha256"),
        "kernel_url": "http://127.0.0.1:8005",
        "backend": BACKEND,
        "backend_schema": "threshcore_consiliumaudit1125",
        "model": "qwen2.5:7b",
        "model_endpoint": model_endpoint,
        "log_path": env["THRESHCORE_LOG_PATH"],
        "write_enabled": False,
        "role_acl_enabled": True,
        "account": "reused isolated standard role 0; credentials not persisted",
        "role_registration_token": "inherited in memory; not persisted",
    }
    (evidence_dir / "fixture-kernel-config.json").write_text(
        json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    proc = None
    log = None
    workflow_rc = 99
    try:
        log = (kernel_dir / "kernel-launch.log").open("w", encoding="utf-8")
        proc = subprocess.Popen(["bash", str(INTEGRATION / "start_kernel_validation.sh")],
                                cwd=INTEGRATION, env=env, stdout=log, stderr=subprocess.STDOUT,
                                start_new_session=True)
        status = wait_kernel("http://127.0.0.1:8005", proc, source_status.get("code_sha256"))
        config["fixture_kernel_pid"] = proc.pid
        config["fixture_kernel_sha256"] = status.get("code_sha256")
        (evidence_dir / "fixture-kernel-config.json").write_text(
            json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        command = [str(AIOS_PYTHON), str(INTEGRATION / "live_workflow.py"),
                   "--kernel", "http://127.0.0.1:8005", "--workers", "4",
                   "--fixture-mount", args.mount, "--service-unit", args.unit,
                   "--output-dir", str(workflow_dir)]
        result = subprocess.run(command, cwd=INTEGRATION, env=env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        workflow_rc = result.returncode
        (evidence_dir / "workflow-console.txt").write_text(result.stdout, encoding="utf-8")
        records = sorted(workflow_dir.glob("live-workflow-*.json"))
        if len(records) != 1:
            raise RuntimeError(f"expected one workflow record, found {len(records)}")
        workflow = json.loads(records[0].read_text(encoding="utf-8"))
        facts = workflow.get("evidence", {})
        provenance = {ref: item.get("raw", {}).get("provenance", {}) for ref, item in facts.items()}
        summary = {
            "workflow_record": records[0].name,
            "workflow_status": workflow.get("status"),
            "workers": workflow.get("workers"),
            "kernel_sha256": workflow.get("kernel_identity", {}).get("code_sha256"),
            "evidence_refs": sorted(facts),
            "tool_provenance_sources": {ref: value.get("source") for ref, value in provenance.items()},
            "tool_calls": sum(len(agent.get("tool_calls", [])) for agent in workflow.get("agents", {}).values()),
            "model_calls": sum(len(agent.get("llm_calls", [])) for agent in workflow.get("agents", {}).values()),
            "bidirectional_messages": len(workflow.get("messages", [])),
            "root_cause_chain": workflow.get("final", {}).get("fixture_root_cause_chain"),
            "write_authorized": workflow.get("final", {}).get("write_authorized"),
            "workflow_exit_code": workflow_rc,
        }
        (evidence_dir / "workflow-summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(summary, ensure_ascii=False), flush=True)
        return 0 if workflow.get("status") == "passed" else 2
    finally:
        if proc is not None:
            stop_owned(proc, kernel_dir)
        if log is not None:
            log.close()
        env.pop("AIOS_ROLE_REGISTRATION_TOKEN", None)
        env.pop("THRESHCORE_INTEGRATION_PASSWORD", None)


if __name__ == "__main__":
    raise SystemExit(main())
