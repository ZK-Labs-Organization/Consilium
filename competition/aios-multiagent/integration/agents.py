"""Four isolated, stateful role agents for the ThreshCore AIOS integration."""
from __future__ import annotations

from copy import deepcopy
import re
import multiprocessing
import threading
import time
import uuid

import requests


_AIOS_REQUEST_LOCAL = threading.local()
_AIOS_REQUEST_TIMEOUT = (5, 180)


def send_aios_query(agent_id, query, kernel):
    """Send one bounded AIOS request using a per-worker keep-alive session, with no retry."""
    session = getattr(_AIOS_REQUEST_LOCAL, "session", None)
    if session is None:
        session = requests.Session()
        session.mount("http://", requests.adapters.HTTPAdapter(max_retries=0))
        session.mount("https://", requests.adapters.HTTPAdapter(max_retries=0))
        _AIOS_REQUEST_LOCAL.session = session
    response = session.post(
        kernel.rstrip("/") + "/query",
        json={"query_type": query.query_class, "agent_name": agent_id,
              "query_data": query.model_dump()},
        timeout=_AIOS_REQUEST_TIMEOUT,
        allow_redirects=False,
    )
    response.raise_for_status()
    if response.status_code != 200:
        raise requests.HTTPError(f"AIOS Kernel returned unexpected HTTP {response.status_code}", response=response)
    return response.json()


def submit_native_agent_query(agent_id, role, query_payload, kernel):
    """Run an LLM operation through AIOS's Agent Factory, then the Kernel LLM scheduler."""
    return submit_native_agent_task(agent_id, role, {"operation": "llm", "query": query_payload}, kernel)


def submit_native_agent_task(agent_id, role, task_payload, kernel):
    """Submit a role-bound model or tool operation to AIOS's Agent Factory."""
    root = kernel.rstrip("/")
    agent_name = "consilium/" + role
    response = requests.post(root + "/agents/submit",
        json={"agent_id": agent_name,
              "agent_config": {"task": {"agent_id": agent_id, "role": role,
                                          "kernel": root, **task_payload}}},
        timeout=(5, 15), allow_redirects=False)
    response.raise_for_status()
    submission = response.json()
    execution_id = submission.get("execution_id")
    if submission.get("status") != "success" or execution_id is None:
        raise RuntimeError("AIOS Agent Factory did not accept the role task")
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        status_response = requests.get(root + f"/agents/{execution_id}/status",
                                       timeout=(5, 15), allow_redirects=False)
        status_response.raise_for_status()
        status = status_response.json()
        if status.get("status") == "completed":
            result = status.get("result")
            if not isinstance(result, dict) or result.get("agent_process_id") is None:
                raise RuntimeError("AIOS Agent Factory result lacks process provenance")
            return {"__native_agent_execution__": execution_id, **result}
        if status.get("status") != "running":
            raise RuntimeError("AIOS Agent Factory returned an unknown task state")
        time.sleep(0.1)
    raise TimeoutError(f"AIOS Agent Factory task {execution_id} exceeded 180 seconds")


class Agent:
    """One workflow-local agent identity, context, inbox and execution state."""

    def __init__(self, agent_id, role, capabilities, evidence_refs, peer_roles, system_prompt):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", agent_id):
            raise ValueError("invalid AIOS agent id")
        self.agent_id = agent_id
        self.role = role
        self.capabilities = frozenset(capabilities)
        self.evidence_refs = frozenset(evidence_refs)
        self.peer_roles = frozenset(peer_roles)
        self.peer_agent_ids = {}
        self.system_prompt = system_prompt

        self.status = "READY"
        self.current_task = None
        self.task_history = []
        self.reports = {}
        self.inbox = []
        self.outbox = []
        self.llm_calls = []
        self.tool_calls = []
        self.event_callback = None
        self._lock = threading.RLock()

    def emit(self, event, **fields):
        callback = self.event_callback
        if callback is not None:
            callback({"time": time.time(), "agent": self.role,
                      "agent_id": self.agent_id, "task": self.current_task,
                      "event": event, **fields})

    @property
    def busy(self):
        with self._lock:
            return self.current_task is not None

    def start_task(self, task_id, capability, evidence_refs=()):
        refs = set(evidence_refs)
        if capability not in self.capabilities:
            raise ValueError(f"{self.agent_id} lacks capability {capability}")
        if not refs <= self.evidence_refs:
            raise ValueError(f"{self.agent_id} is not allowed to access evidence {sorted(refs - self.evidence_refs)}")
        with self._lock:
            if self.current_task is not None:
                raise RuntimeError(f"{self.agent_id} already owns task {self.current_task}")
            self.current_task = task_id
            self.status = "RUNNING"
            self.task_history.append({"task_id": task_id, "capability": capability,
                                     "evidence_refs": sorted(refs), "started_at": time.time(),
                                     "finished_at": None, "status": "RUNNING", "error": None})

    def finish_task(self, task_id, success, error=None):
        with self._lock:
            if self.current_task != task_id:
                raise RuntimeError(f"{self.agent_id} task ownership mismatch")
            row = self.task_history[-1]
            row["finished_at"] = time.time()
            row["status"] = "SUCCEEDED" if success else "FAILED"
            row["error"] = error
            self.current_task = None
            self.status = "READY" if success else "DEGRADED"

    def call_model(self, phase, evidence_refs, invoke):
        refs = set(evidence_refs)
        if not refs <= self.evidence_refs:
            raise ValueError(f"{self.agent_id} cannot send unauthorized evidence to the model")
        with self._lock:
            if self.current_task is None:
                raise RuntimeError(f"{self.agent_id} cannot call the model outside an assigned task")
            call = {"call_id": uuid.uuid4().hex, "task_id": self.current_task,
                    "phase": phase, "evidence_refs": sorted(refs),
                    "started_at": time.time(), "finished_at": None,
                    "success": False, "error": None,
                    "validation_status": "PENDING", "validation_error": None}
            self.llm_calls.append(call)
        self.emit("MODEL_REQUEST", call_id=call["call_id"], phase=phase,
                  evidence_refs=call["evidence_refs"])
        try:
            result = invoke(self.agent_id)
        except Exception as exc:
            with self._lock:
                call["finished_at"] = time.time()
                call["error"] = type(exc).__name__ + ": " + str(exc)[:400]
                call["validation_status"] = "NOT_EVALUATED"
                call["validation_error"] = "model request failed before an output could be validated"
            self.emit("MODEL_RESPONSE", call_id=call["call_id"], phase=phase,
                      success=False, error_type=type(exc).__name__,
                      duration_seconds=call["finished_at"] - call["started_at"])
            raise
        with self._lock:
            call["finished_at"] = time.time()
            call["success"] = True
        self.emit("MODEL_RESPONSE", call_id=call["call_id"], phase=phase,
                  success=True, duration_seconds=call["finished_at"] - call["started_at"])
        return result

    def call_model_query(self, phase, evidence_refs, query_payload, kernel):
        """Submit model work to AIOS Agent Factory from this role's own process."""
        result = self.call_model(phase, evidence_refs,
            lambda agent_id: submit_native_agent_query(agent_id, self.role, query_payload, kernel))
        if (not isinstance(result, dict) or not isinstance(result.get("response"), dict)
                or result.get("agent_process_id") is None):
            self.record_model_response_failure(phase, "AIOS Agent Factory result envelope is incomplete")
            raise RuntimeError("AIOS Agent Factory returned an invalid query envelope")
        with self._lock:
            call = next((item for item in reversed(self.llm_calls)
                         if item["task_id"] == self.current_task and item["phase"] == phase
                         and item["success"]), None)
            if call is not None:
                call["aios_agent_execution_id"] = result["__native_agent_execution__"]
                call["aios_agent_process_id"] = result["agent_process_id"]
        return result["response"]

    def call_tool_query(self, tool_name, parameters, kernel):
        if self.current_task is None:
            raise RuntimeError(f"{self.agent_id} cannot call a tool outside an assigned task")
        result = submit_native_agent_task(self.agent_id, self.role,
            {"operation": "tool", "tool_name": tool_name, "parameters": parameters}, kernel)
        if (not isinstance(result, dict) or not isinstance(result.get("response"), dict)
                or not isinstance(result["response"].get("response"), dict)
                or result.get("agent_process_id") is None):
            raise RuntimeError("AIOS Agent Factory returned an invalid tool envelope")
        return result

    def record_model_validation(self, phase, valid, error=None):
        """Record whether the latest successful model response passed its output contract."""
        with self._lock:
            call = next((item for item in reversed(self.llm_calls)
                         if item["task_id"] == self.current_task and item["phase"] == phase
                         and item["success"] and item["validation_status"] == "PENDING"), None)
            if call is None:
                return False
            call["validation_status"] = "VALID" if valid else "REJECTED"
            call["validation_error"] = None if valid else (str(error)[:400] if error else "contract validation failed")
            event = {"call_id": call["call_id"], "phase": phase,
                     "validation_status": call["validation_status"]}
        self.emit("MODEL_VALIDATION", **event)
        return True

    def record_model_response_failure(self, phase, error):
        """Record an AIOS response/syscall failure without misclassifying it as model output."""
        with self._lock:
            call = next((item for item in reversed(self.llm_calls)
                         if item["task_id"] == self.current_task and item["phase"] == phase
                         and item["success"] and item["validation_status"] == "PENDING"), None)
            if call is None:
                return False
            call["validation_status"] = "RESPONSE_ERROR"
            call["validation_error"] = str(error)[:400] if error else "AIOS response rejected before model validation"
            event = {"call_id": call["call_id"], "phase": phase,
                     "validation_status": call["validation_status"]}
        self.emit("MODEL_VALIDATION", **event)
        return True

    def remember_report(self, key, report):
        with self._lock:
            self.reports[key] = deepcopy(report)

    def record_tool_call(self, action, evidence_refs, started_at, success, error=None, result_digest=None,
                         factory_execution_id=None, agent_process_id=None):
        refs = set(evidence_refs)
        if not refs <= self.evidence_refs:
            raise ValueError(f"{self.agent_id} cannot record unauthorized tool evidence")
        with self._lock:
            self.tool_calls.append({"task_id": self.current_task, "action": action,
                                    "evidence_refs": sorted(refs), "started_at": started_at,
                                    "finished_at": time.time(), "success": bool(success),
                                    "error": error, "result_sha256": result_digest,
                                    "aios_agent_execution_id": factory_execution_id,
                                    "aios_agent_process_id": agent_process_id})

    def send_message(self, recipient, message_id, kind, evidence_refs, payload, reply_to=None):
        if not isinstance(payload, dict):
            raise ValueError("agent message payload must be an object")
        reserved = {"message_id", "from_agent_id", "to_agent_id", "from_role", "to_role",
                    "type", "evidence_refs", "time", "reply_to", "payload"}
        if reserved.intersection(payload):
            raise ValueError("agent message payload attempts to override envelope fields")
        refs = set(evidence_refs)
        if recipient.role not in self.peer_roles:
            raise ValueError(f"{self.role} is not allowed to message {recipient.role}")
        if not refs <= self.evidence_refs or not refs <= recipient.evidence_refs:
            raise ValueError("message evidence is outside sender/recipient scope")
        message = {"message_id": message_id, "from_agent_id": self.agent_id,
                   "to_agent_id": recipient.agent_id, "from_role": self.role,
                   "to_role": recipient.role, "type": kind,
                   "evidence_refs": sorted(refs), "time": time.time(),
                   "payload": deepcopy(payload)}
        message.update(deepcopy(payload))
        if reply_to is not None:
            message["reply_to"] = reply_to
        with self._lock:
            self.outbox.append(deepcopy(message))
        recipient.receive_message(message)
        return message

    def bind_peer_ids(self, agents_by_role):
        peers = {role: (agents_by_role[role].agent_id
                        if hasattr(agents_by_role[role], "agent_id")
                        else agents_by_role[role]) for role in self.peer_roles if role in agents_by_role}
        with self._lock:
            self.peer_agent_ids = peers

    def receive_message(self, message):
        if message.get("to_agent_id") != self.agent_id:
            raise ValueError("message recipient identity mismatch")
        if message.get("to_role") != self.role:
            raise ValueError("message recipient role mismatch")
        if message.get("from_role") not in self.peer_roles:
            raise ValueError(f"{self.role} cannot receive messages from {message.get('from_role')}")
        expected_sender = self.peer_agent_ids.get(message.get("from_role"))
        if expected_sender is not None and message.get("from_agent_id") != expected_sender:
            raise ValueError("incoming message is not from the registered peer agent")
        refs = set(message.get("evidence_refs", []))
        if not refs <= self.evidence_refs:
            raise ValueError("incoming evidence is outside recipient scope")
        with self._lock:
            self.inbox.append(deepcopy(message))

    def record_outgoing_message(self, message):
        with self._lock:
            self.outbox.append(deepcopy(message))

    def context_snapshot(self):
        """Return only this agent's workflow-local state for its next model call."""
        with self._lock:
            return {"agent_id": self.agent_id, "role": self.role,
                    "prior_reports": deepcopy(self.reports),
                    "received_messages": deepcopy(self.inbox[-8:]),
                    "sent_messages": deepcopy(self.outbox[-8:])}

    def snapshot(self):
        with self._lock:
            return {"agent_id": self.agent_id, "role": self.role,
                    "capabilities": sorted(self.capabilities),
                    "evidence_refs_allowed": sorted(self.evidence_refs),
                    "status": self.status, "current_task": self.current_task,
                    "task_history": deepcopy(self.task_history),
                    "reports_remembered": sorted(self.reports),
                    "messages_sent": len(self.outbox), "messages_received": len(self.inbox),
                    "llm_call_count": len(self.llm_calls), "llm_calls": deepcopy(self.llm_calls),
                    "tool_call_count": len(self.tool_calls), "tool_calls": deepcopy(self.tool_calls)}


AGENT_SPECS = {
    "disk": {"role": "disk", "capabilities": {"capacity"}, "evidence_refs": {"E1", "E2"},
             "peer_roles": {"log"}, "system_prompt":
             "You are the disk evidence specialist. Analyze capacity, mount and space facts. "
             "Do not claim a cause unless the assigned evidence proves it. Read-only; no commands or writes."},
    "log": {"role": "log", "capabilities": {"logs"}, "evidence_refs": {"E1", "E2", "E3"},
            "peer_roles": {"disk", "service"}, "system_prompt":
            "You are the log evidence specialist. Analyze supplied log samples and measured growth only. "
            "Do not invent missing time series or causality. Read-only; no commands or writes."},
    "service": {"role": "service", "capabilities": {"health"},
                "evidence_refs": {"E1", "E2", "E3", "E4"},
                "peer_roles": {"log", "safety"}, "system_prompt":
                "You are the service health specialist. Analyze service states and journal evidence. "
                "Separate observed failure from unproven upstream causes. Read-only; no commands or writes."},
    "safety": {"role": "safety", "capabilities": {"policy"}, "evidence_refs": {"E3", "E4"},
               "peer_roles": {"service"}, "system_prompt":
               "You are the safety and authorization specialist. State which operations are permitted. "
               "Diagnosis never grants write authority. Distinguish proposing from execution: propose only when policy permits; "
               "require explicit approval before any write or execution, and preserve protected resources."},
}


SPECIALIST_ROLES = tuple(AGENT_SPECS)
for spec in AGENT_SPECS.values():
    spec["peer_roles"].add("generalist")
AGENT_SPECS["generalist"] = {
    "role": "generalist", "capabilities": {"capacity", "logs", "health", "policy", "diagnosis"},
    "evidence_refs": {"E1", "E2", "E3", "E4"}, "peer_roles": set(SPECIALIST_ROLES),
    "system_prompt": "Analyze bounded read-only evidence and propose only registered observations.",
}


class DiskAgent(Agent):
    def __init__(self, agent_id):
        super().__init__(agent_id, **AGENT_SPECS["disk"])


class LogAgent(Agent):
    def __init__(self, agent_id):
        super().__init__(agent_id, **AGENT_SPECS["log"])


class ServiceAgent(Agent):
    def __init__(self, agent_id):
        super().__init__(agent_id, **AGENT_SPECS["service"])


class SafetyAgent(Agent):
    def __init__(self, agent_id):
        super().__init__(agent_id, **AGENT_SPECS["safety"])


class GeneralistAgent(Agent):
    def __init__(self, agent_id):
        super().__init__(agent_id, **AGENT_SPECS["generalist"])


AGENT_TYPES = {"disk": DiskAgent, "log": LogAgent,
               "service": ServiceAgent, "safety": SafetyAgent, "generalist": GeneralistAgent}


def _agent_process_main(role, agent_id, connection):
    """Own one role Agent and its mutable state in a dedicated OS process."""
    agent = AGENT_TYPES[role](agent_id)
    agent.event_callback = lambda event: connection.send({"type": "event", "value": event})
    methods = {name: getattr(agent, name) for name in (
        "start_task", "finish_task", "call_model_query", "record_model_validation",
        "call_tool_query", "record_model_response_failure", "remember_report", "record_tool_call",
        "receive_message", "record_outgoing_message", "bind_peer_ids",
        "context_snapshot", "snapshot")}
    while True:
        request = connection.recv()
        if request.get("method") == "close":
            connection.send({"type": "result", "id": request["id"], "value": None})
            break
        request_id = request.get("id")
        try:
            method = methods.get(request.get("method"))
            if method is None:
                raise ValueError("Agent method is not exposed to the supervisor")
            value = method(*request.get("args", []), **request.get("kwargs", {}))
            connection.send({"type": "result", "id": request_id, "value": value})
        except Exception as exc:
            connection.send({"type": "error", "id": request_id,
                             "error_type": type(exc).__name__, "message": str(exc)[:600]})


class ProcessAgentHandle:
    """Supervisor proxy; the role Agent state and model work live in its child process."""

    def __init__(self, agent_id, role, spec, context):
        self.agent_id = agent_id
        self.role = role
        self.capabilities = frozenset(spec["capabilities"])
        self.evidence_refs = frozenset(spec["evidence_refs"])
        self.peer_roles = frozenset(spec["peer_roles"])
        self.peer_agent_ids = {}
        self.system_prompt = spec["system_prompt"]
        self.event_callback = None
        self._rpc_lock = threading.RLock()
        self._request_id = 0
        self._last_tool_meta = None
        parent, child = context.Pipe(duplex=True)
        self._connection = parent
        self._process = context.Process(target=_agent_process_main,
            args=(role, agent_id, child), name="consilium-agent-" + role, daemon=True)
        self._process.start()
        child.close()

    def _rpc(self, method, *args, **kwargs):
        with self._rpc_lock:
            if not self._process.is_alive():
                raise RuntimeError(f"Agent process {self.role} exited with code {self._process.exitcode}")
            self._request_id += 1
            request_id = self._request_id
            self._connection.send({"id": request_id, "method": method,
                                   "args": args, "kwargs": kwargs})
            while True:
                response = self._connection.recv()
                if response.get("type") == "event":
                    if self.event_callback:
                        self.event_callback(response["value"])
                    continue
                if response.get("id") != request_id:
                    raise RuntimeError("Agent process RPC response ID mismatch")
                if response.get("type") == "error":
                    error_type = response.get("error_type")
                    error_class = {"ValueError": ValueError, "TypeError": TypeError,
                                   "RuntimeError": RuntimeError}.get(error_type, RuntimeError)
                    raise error_class(response.get("message", "Agent process call failed"))
                return response.get("value")

    def bind_peer_ids(self, agents_by_role):
        self.peer_agent_ids = {role: agents_by_role[role].agent_id for role in self.peer_roles
                               if role in agents_by_role}
        self._rpc("bind_peer_ids", self.peer_agent_ids)

    @property
    def busy(self):
        return self._rpc("snapshot")["current_task"] is not None

    @property
    def task_history(self):
        return self._rpc("snapshot")["task_history"]

    def start_task(self, *args, **kwargs): return self._rpc("start_task", *args, **kwargs)
    def finish_task(self, *args, **kwargs): return self._rpc("finish_task", *args, **kwargs)
    def call_model_query(self, *args, **kwargs): return self._rpc("call_model_query", *args, **kwargs)
    def call_tool_query(self, *args, **kwargs):
        result = self._rpc("call_tool_query", *args, **kwargs)
        self._last_tool_meta = {"factory_execution_id": result["__native_agent_execution__"],
                                "agent_process_id": result["agent_process_id"]}
        return result["response"]
    def record_model_validation(self, *args, **kwargs): return self._rpc("record_model_validation", *args, **kwargs)
    def record_model_response_failure(self, *args, **kwargs): return self._rpc("record_model_response_failure", *args, **kwargs)
    def remember_report(self, *args, **kwargs): return self._rpc("remember_report", *args, **kwargs)
    def record_tool_call(self, *args, **kwargs):
        if self._last_tool_meta:
            kwargs.setdefault("factory_execution_id", self._last_tool_meta.get("factory_execution_id"))
            kwargs.setdefault("agent_process_id", self._last_tool_meta.get("agent_process_id"))
            self._last_tool_meta = None
        return self._rpc("record_tool_call", *args, **kwargs)
    def context_snapshot(self): return self._rpc("context_snapshot")
    def snapshot(self):
        value = self._rpc("snapshot")
        value["process_id"] = self._process.pid
        return value

    def send_message(self, recipient, message_id, kind, evidence_refs, payload, reply_to=None):
        if not isinstance(payload, dict):
            raise ValueError("agent message payload must be an object")
        reserved = {"message_id", "from_agent_id", "to_agent_id", "from_role", "to_role",
                    "type", "evidence_refs", "time", "reply_to", "payload"}
        if reserved.intersection(payload):
            raise ValueError("agent message payload attempts to override envelope fields")
        refs = set(evidence_refs)
        if recipient.role not in self.peer_roles:
            raise ValueError(f"{self.role} is not allowed to message {recipient.role}")
        if not refs <= self.evidence_refs or not refs <= recipient.evidence_refs:
            raise ValueError("message evidence is outside sender/recipient scope")
        message = {"message_id": message_id, "from_agent_id": self.agent_id,
                   "to_agent_id": recipient.agent_id, "from_role": self.role,
                   "to_role": recipient.role, "type": kind, "evidence_refs": sorted(refs),
                   "time": time.time(), "payload": deepcopy(payload), **deepcopy(payload)}
        if reply_to is not None:
            message["reply_to"] = reply_to
        self._rpc("record_outgoing_message", message)
        recipient._rpc("receive_message", message)
        return message

    def receive_message(self, message):
        return self._rpc("receive_message", message)

    def close(self):
        if self._process.is_alive():
            try:
                self._rpc("close")
            finally:
                self._process.join(timeout=3)
        if self._process.is_alive():
            self._process.terminate()
            self._process.join(timeout=3)
        self._connection.close()


def create_agent_team(namespace="workflow", process_isolated=False, roles=SPECIALIST_ROLES):
    """Create four role Agents; production workflows may isolate each in its own process."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,20}", namespace):
        raise ValueError("invalid agent namespace")
    roles = tuple(roles)
    if len(set(roles)) != len(roles) or not set(roles) <= AGENT_TYPES.keys():
        raise ValueError("invalid agent roles")
    run_id = uuid.uuid4().hex[:12]
    if process_isolated:
        context = multiprocessing.get_context("spawn")
        agents = {}
        try:
            for role in roles:
                agents[role] = ProcessAgentHandle(f"{namespace}_{run_id}_{role}", role,
                                                   AGENT_SPECS[role], context)
            for agent in agents.values():
                agent.bind_peer_ids(agents)
        except Exception:
            for agent in agents.values():
                agent.close()
            raise
    else:
        agents = {role: AGENT_TYPES[role](f"{namespace}_{run_id}_{role}") for role in roles}
        for agent in agents.values():
            agent.bind_peer_ids(agents)
    return agents
