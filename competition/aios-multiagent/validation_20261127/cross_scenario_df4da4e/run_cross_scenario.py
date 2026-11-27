"""Run additional paired scenarios with a dedicated local AIOS Kernel."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import secrets
import signal
import socket
import subprocess
import sys
import time
from urllib.parse import urlparse

import requests


PROJECT = Path(__file__).resolve().parents[2]
FIXTURES = (
    "service_permission_001",
    "no_fault_001",
    "contradictory_evidence_001",
    "service_permission_holdout_001",
)
DUAL_CAUSE = "dual_cause_pressure_001"
MODEL = "qwen2.5:7b"
KERNEL = "http://127.0.0.1:8005"


def get_json(url):
    response = requests.get(url, timeout=4)
    response.raise_for_status()
    return response.json()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def start_and_measure(args, run_dir):
    model = next(item for item in get_json(args.model_endpoint + "/api/tags")["models"]
                 if item["name"] == MODEL)
    kernel_sha = sha(PROJECT / "integration/kernel.py")
    pairs_by_name = dict.fromkeys(FIXTURES, args.pairs)
    if args.dual_cause_pairs:
        pairs_by_name[DUAL_CAUSE] = args.dual_cause_pairs
    fixtures = [PROJECT / "fixtures_v2" / name / "scenario.json" for name in pairs_by_name]
    source_paths = [PROJECT / name for name in (
        "integration/agents.py", "integration/kernel.py", "integration/role_access.py", "integration/workflow.py",
        "tools/scenario_runner.py", "tools/score_scenarios.py", "tools/benchmark_scenario.py",
    )]
    manifest = {
        "runtime_git_commit": args.runtime_git_commit,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "model": {"name": MODEL, "digest": model["digest"], "endpoint": args.model_endpoint},
        "ollama_version": get_json(args.model_endpoint + "/api/version").get("version"),
        "pairs_per_fixture": pairs_by_name,
        "fixture_origin": {
            "service_permission_holdout_001": "new fixture frozen before this run, after model and runner fixes",
        },
        "sha256": {str(path.relative_to(PROJECT)): sha(path)
                   for path in [*source_paths, *fixtures, Path(__file__).resolve()]},
    }
    write_json(run_dir / "manifest.json", manifest)
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 8005)) == 0:
            raise RuntimeError("port 8005 is occupied")
    kernel_dir = run_dir / "kernel"
    kernel_dir.mkdir()
    env = os.environ.copy()
    for key in ("THRESHCORE_INTEGRATION_USERNAME", "THRESHCORE_INTEGRATION_PASSWORD"):
        env.pop(key, None)
    env.update({
        "AIOS_ROOT": str(args.aios_root),
        "AIOS_PYTHON": sys.executable,
        "AIOS_SOURCE_DIR": str(args.aios_root / "src/AIOS"),
        "AIOS_RUN_DIR": str(kernel_dir),
        "AIOS_INTEGRATION_PORT": "8005",
        "AIOS_OLLAMA_HOST_OVERRIDE": args.model_endpoint,
        "AIOS_ROLE_REGISTRATION_TOKEN": secrets.token_urlsafe(32),
        "THRESHCORE_INTEGRATION_BASE": "http://127.0.0.1:18088/award-log",
    })
    with (kernel_dir / "launch.log").open("w", encoding="utf-8") as log:
        proc = subprocess.Popen(
            ["bash", str(PROJECT / "integration/start_kernel_validation.sh")],
            env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
        )
        try:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline and proc.poll() is None:
                try:
                    identity = get_json(KERNEL + "/integration/status")
                except requests.RequestException:
                    time.sleep(1)
                    continue
                if (identity.get("code_sha256") != kernel_sha or identity.get("write_enabled") is not False
                        or identity.get("role_acl_enabled") is not True
                        or identity.get("model_endpoint") != args.model_endpoint):
                    raise RuntimeError("unexpected benchmark Kernel identity")
                break
            else:
                raise RuntimeError(f"benchmark Kernel failed to start, exit={proc.poll()}")
            write_json(run_dir / "kernel-identity.json", identity)
            for fixture in fixtures:
                print(f"benchmarking {fixture.parent.name}", flush=True)
                subprocess.run([
                    sys.executable, str(PROJECT / "tools/benchmark_scenario.py"),
                    "--fixture", str(fixture), "--kernel", KERNEL,
                    "--pairs", str(pairs_by_name[fixture.parent.name]),
                    "--output-dir", str(run_dir / fixture.parent.name),
                ], env=env, check=True)
            write_json(run_dir / "model-running.json", get_json(args.model_endpoint + "/api/ps"))
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-endpoint", required=True)
    parser.add_argument("--aios-root", type=Path, default=Path.home() / "aios-minimal")
    parser.add_argument("--pairs", type=int, default=5, choices=range(1, 21))
    parser.add_argument("--dual-cause-pairs", type=int, default=0, choices=range(21))
    parser.add_argument("--runtime-git-commit", required=True)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    endpoint = urlparse(args.model_endpoint)
    if endpoint.scheme != "http" or not endpoint.hostname or endpoint.username or endpoint.password:
        parser.error("provide the HTTP address of the local Ollama service without credentials")
    if len(args.runtime_git_commit) != 40 or any(c not in "0123456789abcdef" for c in args.runtime_git_commit):
        parser.error("provide the full Git commit calculated in the host checkout")
    run_dir = args.output_dir.resolve()
    run_dir.mkdir(parents=True, exist_ok=False)
    start_and_measure(args, run_dir)


if __name__ == "__main__":
    main()
