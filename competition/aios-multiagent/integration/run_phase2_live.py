"""Run a real, read-only Phase 2 AIOS to ThreshCore integration in WSL.

The test account password and role registration token are generated in memory,
passed only through the child process environment, and never written to disk.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import signal
import shutil
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit

import requests


AIOS_ROOT = Path.home() / "aios-minimal"
AIOS_PYTHON = AIOS_ROOT / ".venv/bin/python"
AIOS_SOURCE = AIOS_ROOT / "src/AIOS"
INTEGRATION = Path(__file__).resolve().parent
REPO = INTEGRATION.parents[2]
BACKEND = "http://127.0.0.1:8098/award-log"
EXPECTED_SCHEMA = "threshcore_consiliumaudit1125"
BACKEND_LOG = "/home/dministrator/threshcore-consiliumaudit1125/logs/backend.log"
BACKEND_FIXTURES = "/home/dministrator/threshcore-consiliumaudit1125/fixtures"
KERNEL_PORT = 8004


def backend_schema() -> tuple[int, str]:
    """Identify the Linux Java listener and read only its sanitized DB name."""
    matches: list[tuple[int, str]] = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            args = entry.joinpath("cmdline").read_bytes().decode("utf-8", "replace").split("\0")
            if not any(arg in ("--server.port=8098", "--server.port", "8098") for arg in args):
                continue
            env = dict(item.split("=", 1) for item in
                       entry.joinpath("environ").read_bytes().decode("utf-8", "replace").split("\0")
                       if "=" in item)
            raw_url = env.get("DB_URL") or env.get("SPRING_DATASOURCE_URL") or ""
            parsed = urlsplit(re.sub(r"^jdbc:", "", raw_url))
            schema = parsed.path.strip("/").split("/", 1)[0]
            if parsed.scheme not in {"mysql", "mariadb"} or not schema:
                schema = "unverified"
            matches.append((int(entry.name), schema))
        except (OSError, PermissionError, ValueError):
            continue
    if len(matches) != 1:
        raise RuntimeError(f"expected one identifiable backend on port 8098, found {len(matches)}")
    return matches[0]


def read_backend_process(pid: int) -> tuple[list[str], dict[str, str], Path, str]:
    proc = Path("/proc") / str(pid)
    args = [item for item in proc.joinpath("cmdline").read_bytes().decode("utf-8", "replace").split("\0")
            if item]
    env = dict(item.split("=", 1) for item in
               proc.joinpath("environ").read_bytes().decode("utf-8", "replace").split("\0")
               if "=" in item)
    return args, env, Path(os.readlink(proc / "cwd")), os.readlink(proc / "exe")


def refresh_stale_backend(pid: int, schema: str) -> int:
    """Restart only the PID-file-owned test service when its JDK was replaced."""
    pid_file = Path("/home/dministrator/threshcore-consiliumaudit1125/backend.pid")
    expected_cwd = Path("/home/dministrator/threshcore-consiliumaudit1125")
    if not pid_file.is_file() or pid_file.read_text().strip() != str(pid):
        raise RuntimeError("test backend PID file does not identify the verified listener")
    args, old_env, cwd, executable = read_backend_process(pid)
    if (cwd != expected_cwd or "award-log.jar" not in " ".join(args)
            or "--server.port=8098" not in args or schema != EXPECTED_SCHEMA):
        raise RuntimeError("test backend ownership checks failed; refusing to restart it")
    if not executable.endswith("(deleted)"):
        raise RuntimeError("test backend JDK is not stale; refusing an unnecessary restart")
    print("backend_refresh=stale_jdk_confirmed; stopping_owned_test_pid=" + str(pid), flush=True)
    os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and Path(f"/proc/{pid}").exists():
        time.sleep(0.2)
    if Path(f"/proc/{pid}").exists():
        # The PID is rechecked against the same isolated Java command and working directory.
        args_now, _, cwd_now, _ = read_backend_process(pid)
        if cwd_now != expected_cwd or "award-log.jar" not in " ".join(args_now):
            raise RuntimeError("PID identity changed while stopping the isolated backend")
        os.kill(pid, signal.SIGKILL)
        time.sleep(0.2)

    java = shutil.which("java")
    if not java:
        raise RuntimeError("current Java runtime was not found after stopping the stale process")
    log_path = expected_cwd / "logs/backend.log"
    with log_path.open("ab") as log:
        process = subprocess.Popen([java, *args[1:]], cwd=cwd, env=old_env,
                                   stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    pid_file.write_text(str(process.pid), encoding="ascii")
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"refreshed isolated backend exited with code {process.returncode}")
        try:
            response = requests.get(BACKEND + "/actuator/health", timeout=3)
            if response.status_code == 200 and response.json().get("status") == "UP":
                new_pid, new_schema = backend_schema()
                if new_pid != process.pid or new_schema != EXPECTED_SCHEMA:
                    raise RuntimeError("restarted backend identity or database schema did not match")
                print("backend_refresh=ready; new_pid=" + str(new_pid) + "; schema=" + new_schema,
                      flush=True)
                return new_pid
        except requests.RequestException:
            pass
        time.sleep(1)
    raise RuntimeError("restarted isolated backend did not become healthy within 90 seconds")


def current_git_head() -> str:
    """Read the Windows worktree's HEAD through its WSL-visible gitdir pointer."""
    git_marker = REPO / ".git"
    if git_marker.is_dir():
        return subprocess.check_output(["git", "-C", str(REPO), "rev-parse", "HEAD"], text=True).strip()
    marker = git_marker.read_text(encoding="utf-8").strip()
    if not marker.startswith("gitdir:"):
        raise RuntimeError("repository worktree gitdir pointer is malformed")
    windows_gitdir = marker.split(":", 1)[1].strip()
    gitdir = Path(subprocess.check_output(["wslpath", "-u", windows_gitdir], text=True).strip())
    head = (gitdir / "HEAD").read_text(encoding="ascii").strip()
    if not head.startswith("ref: "):
        return head
    ref = head[5:]
    common_file = gitdir / "commondir"
    common = (gitdir / common_file.read_text(encoding="ascii").strip()).resolve() if common_file.exists() else gitdir
    for base in (gitdir, common):
        ref_file = base / ref
        if ref_file.is_file():
            return ref_file.read_text(encoding="ascii").strip()
    packed = common / "packed-refs"
    if packed.is_file():
        for line in packed.read_text(encoding="ascii", errors="replace").splitlines():
            fields = line.split()
            if len(fields) == 2 and fields[1] == ref:
                return fields[0]
    raise RuntimeError("the current worktree HEAD reference could not be resolved")


def git_revision(path: Path) -> str | None:
    try:
        return subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"],
                                       text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def process_environment(pid: int) -> dict[str, str]:
    return dict(item.split("=", 1) for item in
                Path(f"/proc/{pid}/environ").read_bytes().decode("utf-8", "replace").split("\0")
                if "=" in item)


def find_dashboard_pid() -> int:
    candidates = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            args = [item for item in entry.joinpath("cmdline").read_bytes().decode("utf-8", "replace").split("\0")
                    if item]
            if ("dashboard:create_app" not in args or "--port" not in args
                    or args[args.index("--port") + 1] != "8766"
                    or Path(os.readlink(entry / "cwd")) != REPO):
                continue
            env = process_environment(int(entry.name))
            if (env.get("CONSILIUM_KERNEL_URL") and env.get("THRESHCORE_INTEGRATION_BASE")
                    and env.get("AIOS_ROLE_REGISTRATION_TOKEN")):
                candidates.append(int(entry.name))
        except (OSError, PermissionError, IndexError, ValueError):
            continue
    if len(candidates) != 1:
        raise RuntimeError(f"expected one configured local workbench on port 8766, found {len(candidates)}")
    return candidates[0]


def restart_workbench(dashboard_pid: int, output_dir: Path | None) -> int:
    """Reload the checked-out dashboard code without changing its local config."""
    if dashboard_pid <= 0:
        dashboard_pid = find_dashboard_pid()
    proc_path = Path("/proc") / str(dashboard_pid)
    args = [item for item in proc_path.joinpath("cmdline").read_bytes().decode("utf-8", "replace").split("\0")
            if item]
    env = process_environment(dashboard_pid)
    cwd = Path(os.readlink(proc_path / "cwd"))
    if (cwd != REPO or "dashboard:create_app" not in args or "--port" not in args
            or args[args.index("--port") + 1] != "8766"
            or not env.get("AIOS_ROLE_REGISTRATION_TOKEN")
            or env.get("THRESHCORE_INTEGRATION_BASE") != BACKEND
            or env.get("CONSILIUM_KERNEL_URL") != "http://127.0.0.1:8004"):
        raise RuntimeError("dashboard identity or local integration settings did not match; refusing to restart")

    run_id = time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)
    directory = output_dir.resolve() if output_dir else (
        REPO / "competition/aios-multiagent" / f"validation_{time.strftime('%Y%m%d')}" /
        "phase2_live_integration" / f"dashboard-restart-{run_id}")
    if directory.exists() and any(directory.iterdir()):
        raise RuntimeError(f"refusing to reuse a non-empty Dashboard log directory: {directory}")
    directory.mkdir(parents=True, exist_ok=True)
    log_path = directory / "dashboard.log"

    print("dashboard_refresh=stopping_verified_local_pid=" + str(dashboard_pid), flush=True)
    os.kill(dashboard_pid, signal.SIGTERM)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        try:
            state = (Path(f"/proc/{dashboard_pid}/status").read_text(encoding="utf-8")
                     .split("State:", 1)[1].splitlines()[0].strip())
            if state.startswith("Z"):
                break
        except (OSError, IndexError):
            break
        time.sleep(0.2)
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 8766)) == 0:
            try:
                current_args = proc_path.joinpath("cmdline").read_bytes().decode("utf-8", "replace")
                current_cwd = Path(os.readlink(proc_path / "cwd"))
            except OSError:
                current_args, current_cwd = "", Path()
            if current_cwd != REPO or "dashboard:create_app" not in current_args:
                raise RuntimeError("port 8766 changed ownership while stopping the workbench")
            os.kill(dashboard_pid, signal.SIGKILL)

    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(args, cwd=cwd, env=env, stdout=log,
                                   stderr=subprocess.STDOUT, start_new_session=True)
    try:
        deadline = time.monotonic() + 30
        ready = False
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"reloaded workbench exited with code {process.returncode}")
            try:
                page = requests.get("http://127.0.0.1:8766/", timeout=2)
                benchmark = requests.get("http://127.0.0.1:8766/api/benchmark", timeout=2)
                if (page.status_code == 200 and "dual_cause_pressure_001" in page.text
                        and benchmark.status_code == 200):
                    ready = True
                    break
            except requests.RequestException:
                pass
            time.sleep(0.5)
        if not ready:
            raise RuntimeError("reloaded workbench did not expose its updated page and API")
        (directory / "dashboard.pid").write_text(str(process.pid), encoding="ascii")
        metadata = {
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "dashboard_pid": process.pid,
            "dashboard_url": "http://127.0.0.1:8766",
            "kernel_url": env["CONSILIUM_KERNEL_URL"],
            "backend": BACKEND,
            "scenario_option_visible": True,
            "role_acl_token_reused_in_memory": True,
            "log": str(log_path),
        }
        (directory / "dashboard.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"dashboard_refresh": "ready", "dashboard_pid": process.pid,
                          "url": metadata["dashboard_url"], "scenario_option_visible": True,
                          "metadata": str(directory / "dashboard.json")}, ensure_ascii=False), flush=True)
        return 0
    except Exception:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
        raise
    finally:
        env.pop("AIOS_ROLE_REGISTRATION_TOKEN", None)


def start_workbench_kernel(dashboard_pid: int, output_dir: Path | None) -> int:
    """Start the exact loopback Kernel already configured by the workbench."""
    if dashboard_pid <= 0:
        dashboard_pid = find_dashboard_pid()
    dashboard_env = process_environment(dashboard_pid)
    kernel_url = dashboard_env.get("CONSILIUM_KERNEL_URL", "")
    backend = dashboard_env.get("THRESHCORE_INTEGRATION_BASE", "")
    token = dashboard_env.get("AIOS_ROLE_REGISTRATION_TOKEN", "")
    model_endpoint = dashboard_env.get("AIOS_OLLAMA_HOST_OVERRIDE", "")
    parsed_kernel = urlsplit(kernel_url)
    if (parsed_kernel.scheme != "http" or parsed_kernel.hostname not in {"127.0.0.1", "localhost"}
            or parsed_kernel.port not in {8004, 8005, 8006, 8007} or parsed_kernel.path
            or parsed_kernel.query or parsed_kernel.fragment):
        raise RuntimeError("workbench Kernel URL is not an allowed loopback validation port")
    if backend != BACKEND or not token:
        raise RuntimeError("workbench backend or role registration token is not configured for this test instance")
    backend_pid, schema = backend_schema()
    if schema != EXPECTED_SCHEMA:
        raise RuntimeError(f"refusing to start the workbench Kernel against an unrecognized database (schema={schema})")
    gateway = next(line.split()[2] for line in
                   subprocess.check_output(["ip", "route"], text=True).splitlines()
                   if line.startswith("default "))
    expected_model = f"http://{gateway}:11435"
    if model_endpoint != expected_model:
        raise RuntimeError("workbench model override does not target the isolated local Ollama endpoint")
    tags = requests.get(model_endpoint + "/api/tags", timeout=5)
    tags.raise_for_status()
    if "qwen2.5:7b" not in {item.get("name") for item in tags.json().get("models", [])}:
        raise RuntimeError("the workbench Ollama endpoint does not expose qwen2.5:7b")

    port = parsed_kernel.port
    with socket.socket() as probe:
        if probe.connect_ex((parsed_kernel.hostname, port)) == 0:
            raise RuntimeError(f"refusing to reuse an occupied workbench Kernel port {port}")
    run_id = time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)
    directory = output_dir.resolve() if output_dir else (
        REPO / "competition/aios-multiagent" / f"validation_{time.strftime('%Y%m%d')}" /
        "phase2_live_integration" / f"workbench-kernel-{run_id}")
    if directory.exists() and any(directory.iterdir()):
        raise RuntimeError(f"refusing to mix Kernel logs into a non-empty directory: {directory}")
    kernel_dir = directory / "kernel"
    kernel_dir.mkdir(parents=True, exist_ok=True)

    env = dashboard_env.copy()
    env.update({
        "AIOS_ROOT": str(AIOS_ROOT),
        "AIOS_PYTHON": str(AIOS_PYTHON),
        "AIOS_SOURCE_DIR": str(AIOS_SOURCE),
        "AIOS_RUN_DIR": str(kernel_dir),
        "AIOS_INTEGRATION_PORT": str(port),
        "AIOS_ROLE_REGISTRATION_TOKEN": token,
        "AIOS_OLLAMA_HOST_OVERRIDE": model_endpoint,
        "THRESHCORE_INTEGRATION_BASE": backend,
        "THRESHCORE_LINUX_MODE": "1",
        "THRESHCORE_LOG_PATH": dashboard_env.get("THRESHCORE_LOG_PATH", BACKEND_LOG),
        "THRESHCORE_FIXTURE_ROOT": dashboard_env.get("THRESHCORE_FIXTURE_ROOT", BACKEND_FIXTURES),
        "THRESHCORE_INTEGRATION_USERNAME": "aios_ui_" + secrets.token_hex(6),
        "THRESHCORE_INTEGRATION_PASSWORD": secrets.token_hex(32),
        "PYTHONPATH": os.pathsep.join((str(INTEGRATION), str(AIOS_SOURCE),
                                         dashboard_env.get("PYTHONPATH", ""))),
    })
    log = (kernel_dir / "kernel-launch.log").open("w", encoding="utf-8")
    process = subprocess.Popen(["bash", str(INTEGRATION / "start_kernel_validation.sh")],
                               cwd=INTEGRATION, env=env, stdout=log, stderr=subprocess.STDOUT,
                               start_new_session=True)
    try:
        status = wait_for_kernel(kernel_url + "/integration/status", process, env)
        register_standard_account(env)
        (directory / "kernel.pid").write_text(str(process.pid), encoding="ascii")
        metadata = {
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "kernel_pid": process.pid,
            "kernel_url": kernel_url,
            "backend": backend,
            "backend_pid": backend_pid,
            "backend_schema": schema,
            "model": "qwen2.5:7b",
            "read_only": status.get("write_enabled") is False,
            "role_acl_enabled": status.get("role_acl_enabled"),
            "account": "ephemeral standard role 0; password not persisted",
            "kernel_code_sha256": status.get("code_sha256"),
            "run_dir": str(kernel_dir),
        }
        (directory / "workbench-kernel.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"workbench_kernel": "ready", "kernel_url": kernel_url,
                          "backend_schema": schema, "model": "qwen2.5:7b",
                          "read_only": True, "role_acl": True,
                          "kernel_pid": process.pid, "metadata": str(directory / "workbench-kernel.json")},
                         ensure_ascii=False), flush=True)
        return 0
    except Exception:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
        raise
    finally:
        log.close()
        env.pop("AIOS_ROLE_REGISTRATION_TOKEN", None)
        env.pop("THRESHCORE_INTEGRATION_PASSWORD", None)


def stop_workbench_kernel(output_dir: Path) -> int:
    run_dir = output_dir.resolve()
    pid_file = run_dir / "kernel.pid"
    if not pid_file.is_file():
        raise RuntimeError("workbench Kernel PID file was not found")
    pid = int(pid_file.read_text().strip())
    metadata_path = run_dir / "workbench-kernel.json"
    if not metadata_path.is_file():
        raise RuntimeError("workbench Kernel ownership metadata was not found")
    port = urlsplit(json.loads(metadata_path.read_text(encoding="utf-8")).get("kernel_url", "")).port
    if port not in {8004, 8005, 8006, 8007}:
        raise RuntimeError("workbench Kernel metadata contains an invalid port")
    proc = Path("/proc") / str(pid)
    if not proc.exists():
        print("workbench_kernel=already_stopped", flush=True)
        return 0
    command = proc.joinpath("cmdline").read_bytes().decode("utf-8", "replace").replace("\0", " ")
    process_cwd = Path(os.readlink(proc / "cwd"))
    if "uvicorn kernel:app" not in command or f"--port {port}" not in command or process_cwd != AIOS_SOURCE:
        raise RuntimeError("PID does not match the expected AIOS validation Kernel; refusing to stop it")
    os.killpg(pid, signal.SIGTERM)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and proc.exists():
        time.sleep(0.2)
    if proc.exists():
        os.killpg(pid, signal.SIGKILL)
    print("workbench_kernel=stopped; pid=" + str(pid), flush=True)
    return 0


def wait_for_kernel(url: str, process: subprocess.Popen, env: dict[str, str]) -> dict:
    deadline = time.monotonic() + 60
    last_error = "not ready"
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"AIOS Kernel exited during startup with code {process.returncode}")
        try:
            response = requests.get(url, timeout=3)
            response.raise_for_status()
            status = response.json()
            if (status.get("integration") == "threshcore-readonly-v2-evidence"
                    and status.get("kernel") == "AIOS"
                    and status.get("backend") == BACKEND
                    and status.get("model_endpoint") == env["AIOS_OLLAMA_HOST_OVERRIDE"]
                    and status.get("write_enabled") is False
                    and status.get("role_acl_enabled") is True):
                return status
            last_error = "Kernel returned an unexpected integration configuration"
        except Exception as exc:  # Keep readiness diagnostics concise and secret-free.
            last_error = type(exc).__name__
        time.sleep(1)
    raise RuntimeError(f"AIOS Kernel did not become ready: {last_error}")


def register_standard_account(env: dict[str, str]) -> None:
    session = requests.Session()
    session.headers.update({"X-Requested-With": "XMLHttpRequest"})
    payload = {"username": env["THRESHCORE_INTEGRATION_USERNAME"],
               "password": env["THRESHCORE_INTEGRATION_PASSWORD"]}
    response = session.post(BACKEND + "/admin/user/register", json=payload, timeout=15)
    result = response.json()
    if response.status_code != 200 or result.get("code") != 200:
        raise RuntimeError(f"isolated test account registration failed (HTTP {response.status_code})")
    response = session.post(BACKEND + "/admin/user/login", json=payload, timeout=15)
    result = response.json()
    user = result.get("data") or {}
    if (response.status_code != 200 or result.get("code") != 200 or user.get("role") != 0
            or not session.cookies):
        raise RuntimeError("ephemeral account login did not verify as a standard role-0 session")
    print("account_registration=passed; login=passed; role=0; credentials_saved=false", flush=True)


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--kernel-port", type=int, default=KERNEL_PORT,
                        help="unused loopback port for this validation run (8004-8007)")
    parser.add_argument("--model-endpoint",
                        help="WSL-reachable local Ollama endpoint; defaults to the Windows host on port 11435")
    parser.add_argument("--include-public-dataset", action="store_true",
                        help="run the pinned four-case public RCA subset after the live Linux workflow")
    parser.add_argument("--refresh-stale-backend", action="store_true",
                        help="restart only the PID-file-owned isolated backend if its Java executable was replaced")
    lifecycle = parser.add_mutually_exclusive_group()
    lifecycle.add_argument("--start-workbench-kernel", action="store_true",
                           help="start the Kernel matching the running local workbench configuration")
    lifecycle.add_argument("--stop-workbench-kernel", action="store_true",
                           help="stop the validation Kernel in --output-dir after identity checks")
    lifecycle.add_argument("--restart-workbench", action="store_true",
                           help="reload the verified local port-8766 dashboard with its existing process settings")
    parser.add_argument("--dashboard-pid", type=int, default=0,
                        help="explicit local dashboard PID; default discovers the configured port-8766 workbench")
    args = parser.parse_args()
    if args.stop_workbench_kernel:
        if not args.output_dir:
            raise RuntimeError("--stop-workbench-kernel requires --output-dir")
        return stop_workbench_kernel(args.output_dir)
    if args.restart_workbench:
        return restart_workbench(args.dashboard_pid, args.output_dir)
    if args.start_workbench_kernel:
        return start_workbench_kernel(args.dashboard_pid, args.output_dir)
    if args.kernel_port not in {8004, 8005, 8006, 8007}:
        raise RuntimeError("--kernel-port must be one of the isolated validation ports 8004-8007")
    if not AIOS_PYTHON.is_file() or not AIOS_SOURCE.joinpath("aios/__init__.py").is_file():
        raise RuntimeError("the installed AIOS Python environment or source tree is missing")
    backend_pid, schema = backend_schema()
    if schema != EXPECTED_SCHEMA:
        raise RuntimeError(f"refusing to write an account to an unrecognized database (schema={schema})")
    if args.refresh_stale_backend:
        backend_pid = refresh_stale_backend(backend_pid, schema)

    base_health = requests.get(BACKEND + "/actuator/health", timeout=5)
    if base_health.status_code != 200 or base_health.json().get("status") != "UP":
        raise RuntimeError("Linux ThreshCore backend health check failed")
    acceptance = requests.get(BACKEND + "/api/platform/acceptance", timeout=5)
    acceptance.raise_for_status()
    platform = acceptance.json().get("data", {}).get("platform", {})
    if platform.get("osName") != "Linux":
        raise RuntimeError("backend acceptance endpoint did not confirm Linux")

    gateway = next(line.split()[2] for line in
                   subprocess.check_output(["ip", "route"], text=True).splitlines()
                   if line.startswith("default "))
    model_endpoint = args.model_endpoint or f"http://{gateway}:11435"
    parsed_model = urlsplit(model_endpoint)
    if (parsed_model.scheme != "http" or parsed_model.hostname != gateway
            or parsed_model.port not in {11434, 11435} or parsed_model.path not in {"", "/"}
            or parsed_model.query or parsed_model.fragment or parsed_model.username):
        raise RuntimeError("--model-endpoint must be the WSL host gateway on port 11434 or 11435")
    model_endpoint = f"http://{gateway}:{parsed_model.port}"
    tags = requests.get(model_endpoint + "/api/tags", timeout=5)
    tags.raise_for_status()
    models = {item.get("name") for item in tags.json().get("models", [])}
    if "qwen2.5:7b" not in models:
        raise RuntimeError("the isolated Ollama endpoint does not expose qwen2.5:7b")
    model_info = next(item for item in tags.json().get("models", []) if item.get("name") == "qwen2.5:7b")

    run_id = time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)
    output_dir = args.output_dir.resolve() if args.output_dir else (
        REPO / "competition/aios-multiagent" / f"validation_{time.strftime('%Y%m%d')}" /
        "phase2_live_integration" / f"run-{run_id}")
    if output_dir.exists() and any(output_dir.iterdir()):
        raise RuntimeError(f"refusing to mix audit data into a non-empty run directory: {output_dir}")
    kernel_dir = output_dir / "kernel"
    workflow_dir = output_dir / "workflow"
    kernel_dir.mkdir(parents=True, exist_ok=True)
    workflow_dir.mkdir(parents=True, exist_ok=True)
    kernel_script = INTEGRATION / "start_kernel_validation.sh"
    kernel_log_path = kernel_dir / "kernel-launch.log"

    env = os.environ.copy()
    env.update({
        "AIOS_ROOT": str(AIOS_ROOT),
        "AIOS_PYTHON": str(AIOS_PYTHON),
        "AIOS_SOURCE_DIR": str(AIOS_SOURCE),
        "AIOS_RUN_DIR": str(kernel_dir),
        "AIOS_INTEGRATION_PORT": str(args.kernel_port),
        "AIOS_OLLAMA_HOST_OVERRIDE": model_endpoint,
        "AIOS_ROLE_REGISTRATION_TOKEN": secrets.token_hex(32),
        "THRESHCORE_INTEGRATION_BASE": BACKEND,
        "THRESHCORE_LINUX_MODE": "1",
        "THRESHCORE_LOG_PATH": BACKEND_LOG,
        "THRESHCORE_FIXTURE_ROOT": BACKEND_FIXTURES,
        "THRESHCORE_INTEGRATION_USERNAME": "aios_e2e_" + secrets.token_hex(6),
        "THRESHCORE_INTEGRATION_PASSWORD": secrets.token_hex(32),
        "PYTHONPATH": os.pathsep.join((str(INTEGRATION), str(AIOS_SOURCE),
                                         os.environ.get("PYTHONPATH", ""))),
    })
    kernel_process = None
    kernel_log = None
    kernel_status = None
    workflow_path = None
    workflow_result = None
    workflow_rc = 99
    public_dataset_result = None
    public_dataset_rc = None
    try:
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", args.kernel_port)) == 0:
                raise RuntimeError(f"refusing to reuse an occupied AIOS port {args.kernel_port}")
        print(f"preflight=passed; backend_pid={backend_pid}; schema={schema}; platform=Linux; model=qwen2.5:7b",
              flush=True)
        kernel_log = kernel_log_path.open("w", encoding="utf-8")
        kernel_process = subprocess.Popen(
            ["bash", str(kernel_script)], cwd=INTEGRATION, env=env,
            stdout=kernel_log, stderr=subprocess.STDOUT, start_new_session=True)
        kernel_status = wait_for_kernel(f"http://127.0.0.1:{args.kernel_port}/integration/status",
                                        kernel_process, env)
        print("kernel_ready=true; role_acl=true; read_only=true; tool_workers=" +
              str(kernel_status.get("tool_queue_workers")), flush=True)

        register_standard_account(env)
        command = [str(AIOS_PYTHON), str(INTEGRATION / "live_workflow.py"),
                   "--kernel", f"http://127.0.0.1:{args.kernel_port}", "--workers", "4",
                   "--output-dir", str(workflow_dir)]
        result = subprocess.run(command, cwd=INTEGRATION, env=env, text=True,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        workflow_rc = result.returncode
        print(result.stdout, end="", flush=True)
        candidates = sorted(workflow_dir.glob("live-workflow-*.json"),
                            key=lambda path: path.stat().st_mtime)
        if candidates:
            workflow_path = candidates[-1]
            workflow_result = json.loads(workflow_path.read_text(encoding="utf-8"))
            events = workflow_result.get("events", [])
            all_calls = [call for agent in workflow_result.get("agents", {}).values()
                         for call in agent.get("llm_calls", [])]
            calls = len(all_calls)
            valid_calls = sum(call.get("validation_status") == "VALID" for call in all_calls)
            role_events = [json.loads(line) for line in
                           (kernel_dir / "role-access-events.jsonl").read_text(encoding="utf-8").splitlines()]
            tool_events = [json.loads(line) for line in
                           (kernel_dir / "tool-events.jsonl").read_text(encoding="utf-8").splitlines()]
            evidence = workflow_result.get("evidence", {})
            messages = workflow_result.get("messages", [])
            print(json.dumps({
                "workflow_status": workflow_result.get("status"),
                "evidence_tasks": len(evidence),
                "agents": len(workflow_result.get("agents", {})),
                "bidirectional_messages": len(messages),
                "model_requests": calls,
                "validated_model_outputs": valid_calls,
                "model_outputs_retried_or_rejected": calls - valid_calls,
                "role_acl_events": len(role_events),
                "tool_events": len(tool_events),
                "workflow_record": str(workflow_path),
            }, ensure_ascii=False), flush=True)

        if args.include_public_dataset:
            if workflow_rc != 0 or not workflow_result or workflow_result.get("status") != "passed":
                raise RuntimeError("public dataset evaluation requires a successful live Linux workflow")
            public_dir = output_dir / "public_dataset"
            public_command = [str(AIOS_PYTHON), str(INTEGRATION / "public_dataset_eval.py"),
                              "--kernel", f"http://127.0.0.1:{args.kernel_port}",
                              "--output-dir", str(public_dir)]
            public_run = subprocess.run(public_command, cwd=INTEGRATION, env=env, text=True,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            print(public_run.stdout, end="", flush=True)
            public_dataset_rc = public_run.returncode
            public_record = public_dir / "public-dataset-evaluation.json"
            if public_record.is_file():
                public_dataset_result = json.loads(public_record.read_text(encoding="utf-8"))
            if public_dataset_rc != 0 or not public_dataset_result:
                raise RuntimeError("public dataset evaluation did not complete; partial records were retained")

        source_paths = {
            "integration/kernel.py": INTEGRATION / "kernel.py",
            "integration/native_factory.py": INTEGRATION / "native_factory.py",
            "integration/native_agents.py": INTEGRATION / "native_agents.py",
            "integration/role_access.py": INTEGRATION / "role_access.py",
            "integration/live_workflow.py": INTEGRATION / "live_workflow.py",
            "integration/public_dataset_adapter.py": INTEGRATION / "public_dataset_adapter.py",
            "integration/public_dataset_eval.py": INTEGRATION / "public_dataset_eval.py",
            "integration/run_phase2_live.py": INTEGRATION / "run_phase2_live.py",
            "integration/agents.py": INTEGRATION / "agents.py",
            "integration/workflow.py": INTEGRATION / "workflow.py",
            "tools/scenario_runner.py": REPO / "competition/aios-multiagent/tools/scenario_runner.py",
            "tools/benchmark_scenario.py": REPO / "competition/aios-multiagent/tools/benchmark_scenario.py",
            "tools/score_scenarios.py": REPO / "competition/aios-multiagent/tools/score_scenarios.py",
            "validation_20261127/disk_log_review_followup/run.sh": (
                REPO / "competition/aios-multiagent/validation_20261127/disk_log_review_followup/run.sh"),
        }
        source_hashes = {name: hashlib.sha256(path.read_bytes()).hexdigest()
                         for name, path in source_paths.items()}
        if workflow_path:
            manifest = {
                "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "git_head": current_git_head(),
                "backend": BACKEND,
                "backend_pid": backend_pid,
                "backend_schema": schema,
                "platform": platform.get("osName"),
                "model_endpoint": model_endpoint,
                "model": "qwen2.5:7b",
                "model_digest": model_info.get("digest"),
                "python_version": sys.version.split()[0],
                "aios_source": str(AIOS_SOURCE),
                "aios_git_head": git_revision(AIOS_SOURCE),
                "evaluators": {
                    "public_dataset": {"name": "causal-retrieval-v3",
                                       "sha256": source_hashes["integration/public_dataset_eval.py"]},
                    "serial_parallel": {"name": "score_scenarios.score",
                                        "sha256": source_hashes["tools/score_scenarios.py"]},
                },
                "kernel_code_sha256": kernel_status.get("code_sha256"),
                "read_only": kernel_status.get("write_enabled") is False,
                "role_acl_enabled": kernel_status.get("role_acl_enabled"),
                "account": "ephemeral standard role 0; password not persisted",
                "run_id": run_id,
                "source_sha256": source_hashes,
                "workflow_record": workflow_path.name,
                "workflow_sha256": hashlib.sha256(workflow_path.read_bytes()).hexdigest(),
                "workflow_status": workflow_result.get("status") if workflow_result else "missing",
                "public_dataset_record": (str(public_dir / "public-dataset-evaluation.json")
                                           if public_dataset_result else None),
                "public_dataset_cases_completed": (public_dataset_result.get("cases_completed")
                                                   if public_dataset_result else None),
                "public_dataset_commit_accuracy": (public_dataset_result.get("commit_accuracy")
                                                   if public_dataset_result else None),
            }
            manifest_path = output_dir / "environment.json"
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                     encoding="utf-8")
            print(f"environment_manifest={manifest_path}", flush=True)

        if workflow_rc != 0:
            raise RuntimeError(f"live workflow exited with code {workflow_rc}; partial evidence was retained")
        if not workflow_result or workflow_result.get("status") != "passed":
            raise RuntimeError("live workflow result is missing or not passed")
        if len(workflow_result.get("evidence", {})) != 4 or len(workflow_result.get("messages", [])) != 6:
            raise RuntimeError("workflow did not produce four evidence tasks and six bidirectional messages")
        return 0
    finally:
        if kernel_process and kernel_process.poll() is None:
            try:
                os.killpg(kernel_process.pid, signal.SIGTERM)
                kernel_process.wait(timeout=10)
                print("kernel_cleanup=terminated_owned_validation_process", flush=True)
            except subprocess.TimeoutExpired:
                os.killpg(kernel_process.pid, signal.SIGKILL)
                kernel_process.wait(timeout=5)
                print("kernel_cleanup=force_stopped_owned_validation_process", flush=True)
        if kernel_log:
            kernel_log.close()
        for key in ("AIOS_ROLE_REGISTRATION_TOKEN", "THRESHCORE_INTEGRATION_PASSWORD"):
            env.pop(key, None)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"integration_error={type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(1)
