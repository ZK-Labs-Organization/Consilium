"""Local integration entry: AIOS syscalls -> allowlisted ThreshCore reads.

Run from WSL with the AIOS source on PYTHONPATH. No upstream source is edited.
The /query compatibility route preserves SDK LLM parameters and ToolQuery fields.
"""
import asyncio
import hashlib
import json
import logging
import os
from pathlib import Path
from queue import Empty
import re
import secrets
import select
import socket
import socketserver
import subprocess
import sys
import threading
import time
import uuid

import requests
from cerebrum.llm.apis import LLMResponse
from cerebrum.tool.apis import ToolResponse
from fastapi import Header, HTTPException

HERE = Path(__file__).resolve().parent
CODE_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
RUNS = Path(os.environ.get("AIOS_RUN_DIR", str(HERE / "runs"))).expanduser().resolve()
RUNS.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from adapter.client import AdapterConfig, AdapterError, ThreshCoreClient
from role_access import ROLE_ACTIONS, agent_role_from_id, role_action_allowed, valid_service_unit

GATEWAY = next(line.split()[2] for line in subprocess.check_output(
    ["ip", "route"], text=True).splitlines() if line.startswith("default "))
BASE = os.environ.get("THRESHCORE_INTEGRATION_BASE", "http://127.0.0.1:18088/award-log")
LINUX_MODE = os.environ.get("THRESHCORE_LINUX_MODE") == "1" or BASE == "http://127.0.0.1:8088/award-log"
COALESCE_READ_CATALOG = os.environ.get("AIOS_COALESCE_READ_CATALOG", "1") == "1"
BACKEND_TIMEOUT_SECONDS = AdapterConfig.timeout_from_env(default=40.0)
LOG_PATH = os.environ.get("THRESHCORE_LOG_PATH", "/tmp/threshcore-g0/fixtures/logs/demo.log")
FIXTURES = Path(os.environ.get("THRESHCORE_FIXTURE_ROOT", "/tmp/threshcore-g0/fixtures"))
LINUX_ACTIONS = {"log", "log_detail", "service", "service_detail", "service_fixture", "policy",
                 "log_anomaly", "log_healthy"}


class Relay(socketserver.BaseRequestHandler):
    def handle(self):
        with socket.create_connection((GATEWAY, 8088), timeout=10) as upstream:
            sockets = [self.request, upstream]
            while True:
                readable, _, _ = select.select(sockets, [], [], 60)
                if not readable:
                    return
                for source in readable:
                    chunk = source.recv(65536)
                    if not chunk:
                        return
                    (upstream if source is self.request else self.request).sendall(chunk)


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


if BASE == "http://127.0.0.1:18088/award-log":
    relay = Server(("127.0.0.1", 18088), Relay)
    threading.Thread(target=relay.serve_forever, daemon=True).start()
_session = requests.Session()
_session.headers.update({"X-Requested-With": "XMLHttpRequest"})
_client = None
_auth_lock = threading.RLock()
_event_lock = threading.Lock()
_tool_count_lock = threading.Lock()
_tool_inflight = 0
_access_event_lock = threading.Lock()
_registered_agent_roles = {}
_role_registration_token = os.environ.get("AIOS_ROLE_REGISTRATION_TOKEN", "")


def access_event(**fields):
    with _access_event_lock:
        with (RUNS / "role-access-events.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"time": time.time(), **fields}, ensure_ascii=False) + "\n")


def event(**fields):
    with _event_lock:
        with (RUNS / "tool-events.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"time": time.time(), **fields}, ensure_ascii=False) + "\n")


def client():
    global _client
    # Serialize login and cookie replacement; read-only backend requests run outside this lock.
    with _auth_lock:
        if _client is None:
            username = os.environ.get("THRESHCORE_INTEGRATION_USERNAME", "").strip()
            password = os.environ.get("THRESHCORE_INTEGRATION_PASSWORD", "")
            if not username or not password:
                raise RuntimeError(
                    "pre-provisioned ThreshCore credentials are required; set "
                    "THRESHCORE_INTEGRATION_USERNAME and THRESHCORE_INTEGRATION_PASSWORD"
                )
            _session.cookies.clear()
            logged_in = _session.post(BASE + "/admin/user/login",
                                      json={"username": username, "password": password},
                                      timeout=15, allow_redirects=False)
            logged_in.raise_for_status()
            if logged_in.status_code != 200:
                raise RuntimeError("pre-provisioned ThreshCore login returned unexpected HTTP status")
            response = logged_in.json()
            if not isinstance(response, dict) or response.get("code") != 200 or not _session.cookies:
                _session.cookies.clear()
                raise RuntimeError("pre-provisioned ThreshCore login/session rejected")
            user = response.get("data")
            if not isinstance(user, dict) or type(user.get("role")) is not int or user["role"] != 0:
                _session.cookies.clear()
                raise RuntimeError("pre-provisioned ThreshCore integration account must be a standard non-admin user")
            cookie = "; ".join(f"{k}={v}" for k, v in _session.cookies.items())
            _client = ThreshCoreClient(AdapterConfig(
                BASE, timeout_seconds=BACKEND_TIMEOUT_SECONDS, session_cookie=cookie),
                coalesce_read_catalog=COALESCE_READ_CATALOG)
            event(kind="auth_session", auth_mode="preprovisioned_credentials")
        return _client


def refresh_client(stale):
    global _client
    with _auth_lock:
        if _client is stale:
            _client = None
            _session.cookies.clear()
            event(kind="auth_refresh", reason="backend rejected the expired read-only session")


def perform_read(c, action, allowed, params):
    if action == "catalog":
        return [{k: item.get(k) for k in ("name", "status", "operationPermissions", "platformSupport")}
                for item in c.read_catalog()]
    if action == "disk":
        return c.invoke_read("DiskTool", {}, user_message="AIOS first read-only integration")
    if action in {"log", "log_detail", "log_anomaly", "log_healthy"}:
        path = LOG_PATH if action in {"log", "log_detail"} else str(FIXTURES/"logs"/(
            "anomaly.log" if action == "log_anomaly" else "healthy.log"))
        result = c.invoke_read("LogAnalysisTool", {
            "operation": "evidence", "logPath": path, "lines": 120 if action == "log_detail" else 40}, operation="evidence")
        business = result.get("businessData", {})
        if business.get("diagnosisMode") != "EVIDENCE_ONLY" or business.get("modelInvocationAllowed") is not False:
            raise RuntimeError("Backend lacks the required evidence-only log contract")
        return result
    if action == "policy":
        descriptors = c.read_catalog()
        acceptance = requests.get(BASE + "/api/platform/acceptance", timeout=10)
        acceptance.raise_for_status()
        platform = acceptance.json().get("data", {}).get("platform", {})
        if platform.get("osName") != "Linux":
            raise RuntimeError("Linux policy observation requires a Linux backend")
        return {"platform": platform, "integration_write_enabled": False,
            "integration_actions": sorted(allowed), "policy_scope": "integration allowlist and public tool contract; not administrator path policy",
            "tools": [{k: d.get(k) for k in ["name", "status", "operationPermissions", "platformSupport"]}
                      for d in descriptors if d["name"] in {"DiskTool", "LogAnalysisTool", "SystemdTool"}]}
    if action in {"service_fixture", "service_detail"}:
        unit = params.get("unit", "")
        if not valid_service_unit(unit):
            raise ValueError("service status requires a literal systemd service unit name")
        if action == "service_fixture" and not re.fullmatch(r"tc_t3_[0-9a-f]{12}\.service", unit):
            raise ValueError("service_fixture accepts only a T3-owned transient unit name")
        return c.invoke_read("SystemdTool", {"operation": "status", "serviceName": unit},
                             operation="status")
    return c.invoke_read("SystemdTool", {"operation": "failed"}, operation="failed")


class ThreshCoreReadOnly:
    def run(self, params):
        global _tool_inflight
        action = params.get("action")
        allowed = {"catalog", "disk"}
        if LINUX_MODE:
            allowed |= LINUX_ACTIONS
        expected_params = {"action", "unit"} if action in {"service_fixture", "service_detail"} else {"action"}
        if set(params) != expected_params or action not in allowed:
            event(kind="tool_denied", action=str(action)[:80])
            return json.dumps({"ok": False, "error": "READ_ONLY_ALLOWLIST_DENIED"})
        with _tool_count_lock:
            _tool_inflight += 1
            count = _tool_inflight
        event(kind="tool_enter", action=action, inflight=count)
        started = time.perf_counter()
        try:
            for attempt in range(2):
                used_client = client()
                try:
                    result = perform_read(used_client, action, allowed, params)
                    break
                except AdapterError as exc:
                    if attempt != 0 or "HTTP 401:" not in str(exc):
                        raise
                    refresh_client(used_client)
            elapsed = round((time.perf_counter() - started) * 1000)
            event(kind="tool_result", action=action, success=True, elapsed_ms=elapsed,
                  read_catalog=used_client.read_catalog_stats())
            return json.dumps({"ok": True, "action": action, "data": result,
                "provenance": {"backend": BASE, "kernel_sha256": CODE_SHA256,
                               "observed_at": time.time(), "source": "live ThreshCore HTTP response"}}, ensure_ascii=False)
        except Exception as exc:
            # Adapter errors omit request headers and credentials.
            event(kind="tool_result", action=action, success=False,
                  error_type=type(exc).__name__, error=str(exc)[:800])
            return json.dumps({"ok": False, "error_type": type(exc).__name__,
                               "error": str(exc)[:800]}, ensure_ascii=False)
        finally:
            with _tool_count_lock:
                _tool_inflight -= 1
                count = _tool_inflight
            event(kind="tool_leave", action=action, inflight=count)


from model_resources import PRIMARY, SECONDARY, resource_snapshot, llm_queue_workers
from aios.config.config_manager import config
config.config["storage"]["root_dir"] = os.path.join(os.environ.get("AIOS_ROOT") or os.path.expanduser("~/aios-minimal"),
                                                    "integration-storage-" + os.environ.get("AIOS_INTEGRATION_PORT", "8001"))
MODEL_ENDPOINT = os.environ.get("AIOS_OLLAMA_HOST_OVERRIDE", "").strip()
if MODEL_ENDPOINT:
    # The matrix uses a separate Ollama server on the Windows WSL gateway, never the user's 11434 service.
    allowed_model_endpoints = {f"http://{host}:{port}" for host in (GATEWAY, "127.0.0.1")
                               for port in (11435, 11436)}
    if MODEL_ENDPOINT not in allowed_model_endpoints:
        raise RuntimeError("Ollama override must use isolated local port 11435 or 11436")
    for model in config.config["llms"]["models"]:
        if model.get("backend") == "ollama" and model.get("name") == "qwen2.5:7b":
            model["hostname"] = MODEL_ENDPOINT
else:
    MODEL_ENDPOINT = next(model.get("hostname") for model in config.config["llms"]["models"]
                          if model.get("backend") == "ollama" and model.get("name") == "qwen2.5:7b")
SECONDARY_ENABLED = os.environ.get("AIOS_CONSILIUM_SECONDARY_MODEL", "") == SECONDARY
if SECONDARY_ENABLED:
    if not os.environ.get("AIOS_OLLAMA_HOST_OVERRIDE", "").endswith(":11436"):
        raise RuntimeError("The secondary model requires the dual-model endpoint on port 11436")
    models = config.config["llms"]["models"]
    if not any(model.get("name") == PRIMARY and model.get("backend") == "ollama" for model in models):
        raise RuntimeError("The adaptive scheduler requires the primary Ollama route")
    models[:] = [model for model in models if model.get("name") != SECONDARY]
    models.append({"name": SECONDARY, "backend": "ollama", "hostname": MODEL_ENDPOINT})
ALLOWED_MODELS = {PRIMARY, SECONDARY} if SECONDARY_ENABLED else {PRIMARY}
# Keep AIOS's native /agents/submit and status routes, but replace its upstream
# same-process ThreadPool factory with the local process-isolated Agent registry.
import aios.hooks.modules.agent as _aios_agent_hooks
from native_factory import (use_process_factory, shutdown_process_factory,
                            process_factory_status, register_agent_task_payload)
_aios_agent_hooks.useFactory = use_process_factory

# The native FIFO path releases a model group only after its slowest call.
# On the isolated, stateless Ollama endpoint, dequeue one request per worker
# so completed agents can unblock dependent tasks immediately.
LLM_QUEUE_WORKERS = llm_queue_workers(os.environ.get("AIOS_INTEGRATION_LLM_WORKERS", "auto"),
    isolated=bool(os.environ.get("AIOS_OLLAMA_HOST_OVERRIDE")),
    context_manager=config.get_llms_config().get("use_context_manager"))
if LLM_QUEUE_WORKERS == 4:
    if not os.environ.get("AIOS_OLLAMA_HOST_OVERRIDE") or config.get_llms_config().get("use_context_manager"):
        raise RuntimeError("Concurrent LLM dispatch requires isolated Ollama and stateless AIOS")
    from aios.scheduler.fifo_scheduler import FIFOScheduler

    def process_llm_requests(self):
        while self.active:
            try:
                syscall = self.get_llm_syscall()
            except Empty:
                continue
            logging.info("LLM_WORKER_START agent=%s worker=%s", syscall.agent_name, threading.current_thread().name)
            try:
                self.llm.execute_llm_syscalls([syscall])
                if not syscall.event.is_set():
                    raise RuntimeError("AIOS returned without completing the LLM syscall")
            except Exception:
                logging.exception("AIOS LLM dispatch failed")
                syscall.set_status("error")
                syscall.set_response(LLMResponse(response_message=None, error="AIOS LLM dispatch failed",
                                                 finished=True, status_code=500))
                syscall.set_end_time(time.time())
                syscall.event.set()
            finally:
                logging.info("LLM_WORKER_END agent=%s worker=%s", syscall.agent_name, threading.current_thread().name)

    FIFOScheduler.process_llm_requests = process_llm_requests

from runtime import launch

app = launch.app
launch.PROC_DIR = RUNS / "aios-processes"
launch.PROC_DIR.mkdir(parents=True, exist_ok=True)
app.router.on_shutdown.append(shutdown_process_factory)


async def submit_native_agent_safely(config: launch.AgentSubmit):
    """Preserve AIOS's Agent Factory API without printing/persisting the prompt payload."""
    task = config.agent_config.get("task") if isinstance(config.agent_config, dict) else None
    agent_id = task.get("agent_id") if isinstance(task, dict) else None
    role = _registered_agent_roles.get(agent_id)
    if role is None or config.agent_id != "consilium/" + role or task.get("role") != role:
        raise HTTPException(403, "Unregistered Agent or role mismatch")
    factory = launch.active_components.get("factory") or {}
    submit = factory.get("submit")
    if submit is None:
        raise HTTPException(503, "AIOS Agent Factory is unavailable")
    token = register_agent_task_payload(config.agent_id, task)
    try:
        execution_id = submit(agent_name=config.agent_id, task_input={"task_token": token})
    except Exception as exc:
        raise HTTPException(500, "AIOS Agent Factory rejected the task") from exc
    launch.save_agent_process_info(
        agent_id=config.agent_id, execution_id=execution_id,
        config={"role": role, "logical_agent_id": agent_id, "task": "<opaque in-memory payload>"})
    return {"status": "success", "execution_id": execution_id,
            "message": "Agent task submitted to the AIOS process-isolated Factory"}


# Replace only the noisy upstream submit endpoint. Keep its URL and request/response
# contract so SDK clients still submit through AIOS's native Agent Factory component.
app.router.routes[:] = [route for route in app.router.routes
                       if not (getattr(route, "path", None) == "/agents/submit"
                               and "POST" in (getattr(route, "methods", set()) or set()))]
app.add_api_route("/agents/submit", submit_native_agent_safely, methods=["POST"])

handler = logging.FileHandler(RUNS / "kernel.log", encoding="utf-8")
handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
logging.getLogger().addHandler(handler)
launch.active_components["tool"].load_tool_instance = lambda name: (
    ThreshCoreReadOnly() if name == "threshcore/read_only" else
    (_ for _ in ()).throw(ValueError("Tool is not registered in this integration kernel")))

# Upstream FIFO starts one tool queue worker and ToolManager holds one global
# conflict lock throughout tool.run(). This instance registers only a bounded
# read-only tool, so use four workers on the same AIOS tool queue and bypass
# that global lock for this single allowlisted tool. Upstream source is untouched.
def read_only_tool_request(syscall):
    calls = getattr(syscall.query, "tool_calls", None)
    if not isinstance(calls, list) or len(calls) != 1 or calls[0].get("name") != "threshcore/read_only":
        return ToolResponse(response_message="Integration tool allowlist denied", finished=False)
    result = ThreshCoreReadOnly().run(calls[0].get("parameters", {}))
    return ToolResponse(response_message=result, finished=True)


launch.active_components["tool"].address_request = read_only_tool_request
_scheduler = launch.active_components["scheduler"]
for _worker_index in range(1, 4):
    _worker_name = f"integration_read_tool_worker_{_worker_index}"
    _worker = threading.Thread(target=_scheduler.process_tool_requests, name=_worker_name, daemon=True)
    _scheduler.processing_threads[_worker_name] = _worker
    _worker.start()

if LLM_QUEUE_WORKERS == 4:
    if "qwen2.5:7b" not in _scheduler.llm.available_llm_names:
        raise RuntimeError("Concurrent dispatch requires the preloaded qwen2.5:7b model route")
    for _worker_index in range(1, LLM_QUEUE_WORKERS):
        _worker_name = f"integration_llm_worker_{_worker_index}"
        _worker = threading.Thread(target=_scheduler.process_llm_requests, name=_worker_name, daemon=True)
        _scheduler.processing_threads[_worker_name] = _worker
        _worker.start()

# Upstream's tool branch constructs ToolQuery(params=..., operation_type=...),
# inconsistent with installed Cerebrum ToolQuery(tool_calls=...). Keep the fix
# isolated here; LLMQuery is forwarded intact to preserve temperature/token caps.
app.router.routes[:] = [route for route in app.router.routes
                       if getattr(route, "path", None) != "/query"]


@app.get("/integration/status")
async def integration_status():
    return {"integration": "threshcore-readonly-v2-evidence", "kernel": "AIOS",
            "code_sha256": CODE_SHA256,
            "coalesce_read_catalog": COALESCE_READ_CATALOG,
            "backend_timeout_seconds": BACKEND_TIMEOUT_SECONDS,
            "tools": ["threshcore/read_only"], "actions": ["catalog", "disk"] + (
                sorted(LINUX_ACTIONS) if LINUX_MODE else []),
            "backend": BASE, "model_endpoint": MODEL_ENDPOINT, "tool_queue_workers": 4,
            "tool_dispatch": "local read-only workers over AIOS tool queue",
            "llm_queue_workers": LLM_QUEUE_WORKERS,
            "llm_dispatch": "request-scoped native adapter" if LLM_QUEUE_WORKERS == 4 else "native grouped FIFO",
            "agent_factory": process_factory_status(), "write_enabled": False,
            "role_acl_enabled": bool(_role_registration_token),
            "role_action_allowlist": {role: sorted(actions) for role, actions in ROLE_ACTIONS.items()}}


@app.get("/integration/resources")
def integration_resources():
    return resource_snapshot(MODEL_ENDPOINT, SECONDARY_ENABLED)


@app.post("/integration/agents/register")
async def register_agent(payload: dict, x_agent_role_token: str = Header(default="")):
    agent_id = payload.get("agent_id") if isinstance(payload, dict) else None
    role = payload.get("role") if isinstance(payload, dict) else None
    derived_role = agent_role_from_id(agent_id)
    authenticated = bool(_role_registration_token and secrets.compare_digest(
        str(x_agent_role_token), _role_registration_token))
    allowed = authenticated and derived_role == role
    access_event(kind="agent_registration", agent_id=str(agent_id)[:80], claimed_role=str(role)[:24],
                 derived_role=derived_role, allowed=allowed,
                 reason="registered" if allowed else "token_or_identity_mismatch")
    if not allowed:
        raise HTTPException(403, "Agent role registration denied")
    previous = _registered_agent_roles.get(agent_id)
    if previous is not None and previous != role:
        raise HTTPException(409, "Agent ID is already bound to another role")
    _registered_agent_roles[agent_id] = role
    return {"registered": True, "agent_id": agent_id, "role": role}


@app.post("/query")
async def query(request: launch.QueryRequest):
    if request.query_type not in {"llm", "tool"}:
        raise HTTPException(403, "Only LLM and allowlisted read-only tool syscalls enabled")
    agent_id = request.agent_name
    registered_role = _registered_agent_roles.get(agent_id)
    if registered_role is None:
        access_event(kind="syscall_denied", agent_id=str(agent_id)[:80], role=None,
                     action=None, allowed=False, reason="unregistered_agent")
        raise HTTPException(403, "Unregistered Agent identity")
    if request.query_type == "llm" and (LLM_QUEUE_WORKERS == 4 or registered_role == "generalist"):
        routes = request.query_data.llms
        if not isinstance(routes, list) or len(routes) != 1 or not any(
                routes == [{"name": model, "backend": "ollama"}] for model in ALLOWED_MODELS):
            raise HTTPException(403, "This integration requires a single configured local model")
    if request.query_type == "tool":
        calls = request.query_data.tool_calls
        if len(calls) != 1 or calls[0].get("name") != "threshcore/read_only":
            access_event(kind="syscall_denied", agent_id=agent_id, role=registered_role,
                         action=None, allowed=False, reason="tool_name_or_call_count_denied")
            raise HTTPException(403, "Tool is outside integration allowlist")
        parameters = calls[0].get("parameters", {})
        action = parameters.get("action") if isinstance(parameters, dict) else None
        allowed = role_action_allowed(registered_role, action)
        access_event(kind="tool_action", agent_id=agent_id, role=registered_role,
                     action=action, allowed=allowed,
                     reason="role_action_allowlist" if allowed else "role_action_denied")
        if not allowed:
            raise HTTPException(403, "Agent role is not authorized for this tool action")
    logging.info("INTEGRATION_SYSCALL agent=%s type=%s", request.agent_name, request.query_type)
    global _llm_inflight
    rid = str(uuid.uuid4())
    is_llm = request.query_type == "llm"
    if is_llm:
        _llm_inflight += 1
        inflight_event(rid, "enter", request.agent_name, _llm_inflight)
    try:
        return await asyncio.to_thread(launch.execute_request, request.agent_name, request.query_data)
    finally:
        if is_llm:
            _llm_inflight -= 1
            inflight_event(rid, "leave", request.agent_name, _llm_inflight)


_llm_inflight = 0


def inflight_event(rid, kind, agent, count):
    with (RUNS / "kernel-inflight.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"time": time.time(), "request_id": rid, "event": kind,
                                 "agent": agent, "kernel_inflight": count}) + "\n")
