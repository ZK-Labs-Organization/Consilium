"""Process-isolated implementation behind AIOS's native Agent Factory API."""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, Future
from itertools import count
import multiprocessing
import secrets
import threading

from aios.hooks.stores import processes as ProcessStore
from aios.hooks.types.agent import AgentSubmitDeclaration, FactoryParams
from aios.hooks.utils.validate import validate

from native_agents import run_registered_agent


_executor: ProcessPoolExecutor | None = None
_executor_lock = threading.RLock()
_ids = count(100000)
_pending: dict[str, Future] = {}
_agent_payloads: dict[str, tuple[str, dict]] = {}
_max_workers = 0


@validate(FactoryParams)
def use_process_factory(params: FactoryParams):
    """Keep AIOS /agents/submit and /status contracts; execute work in OS processes."""
    global _executor, _max_workers
    with _executor_lock:
        if _executor is not None:
            _executor.shutdown(wait=True, cancel_futures=True)
        _max_workers = max(1, min(params.max_workers, 8))
        _executor = ProcessPoolExecutor(max_workers=_max_workers,
            mp_context=multiprocessing.get_context("spawn"))
        _pending.clear()
        _agent_payloads.clear()
        ProcessStore.clearProcesses()

    @validate(AgentSubmitDeclaration)
    def submit_agent(declaration_params: AgentSubmitDeclaration) -> int:
        name = declaration_params.agent_name
        if name not in {"consilium/disk", "consilium/log", "consilium/service", "consilium/safety"}:
            raise ValueError("Agent name is not registered in the local Consilium Agent Factory")
        task_input = declaration_params.task_input
        if not isinstance(task_input, dict) or set(task_input) != {"task_token"}:
            raise ValueError("Consilium Agent Factory accepts only opaque task tokens")
        with _executor_lock:
            if _executor is None:
                raise RuntimeError("AIOS Agent Factory is not running")
            token = task_input["task_token"]
            payload = _agent_payloads.pop(token, None)
            if payload is None or payload[0] != name:
                raise ValueError("Agent task token is invalid or belongs to another role")
            execution_id = next(_ids)
            future = _executor.submit(run_registered_agent, name, payload[1])
            ProcessStore.addProcess(future, str(execution_id))
            _pending[str(execution_id)] = future
        return execution_id

    def await_agent_execution(process_id: str):
        future = _pending.get(str(process_id))
        if future is None:
            raise FileNotFoundError(f"AIOS Agent execution {process_id} was not found")
        return future.result() if future.done() else None

    return submit_agent, await_agent_execution


def shutdown_process_factory():
    global _executor
    with _executor_lock:
        executor, _executor = _executor, None
    if executor is not None:
        executor.shutdown(wait=True, cancel_futures=True)


def process_factory_status():
    return {"enabled": _executor is not None, "executor": "ProcessPoolExecutor",
            "max_workers": _max_workers, "registered_agents": [
                "consilium/disk", "consilium/log", "consilium/service", "consilium/safety"]}


def register_agent_task_payload(agent_name: str, payload: dict) -> str:
    token = secrets.token_urlsafe(32)
    with _executor_lock:
        _agent_payloads[token] = (agent_name, payload)
    return token
