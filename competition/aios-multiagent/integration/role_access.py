"""Kernel-facing role/action ACL and authenticated Agent registration helper."""
from __future__ import annotations

import os
import re
import requests

ROLE_ACTIONS = {
    "disk": frozenset({"disk"}),
    "log": frozenset({"log", "log_detail", "log_anomaly", "log_healthy"}),
    "service": frozenset({"service", "service_detail", "service_fixture"}),
    "safety": frozenset({"policy"}),
    "generalist": frozenset({"disk", "log", "log_detail", "service", "service_detail", "policy"}),
}


def valid_service_unit(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9@._-]{0,118}\.service", value) is not None


def agent_role_from_id(agent_id: str) -> str | None:
    if not isinstance(agent_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", agent_id):
        return None
    suffix = agent_id.rsplit("_", 1)[-1]
    return suffix if suffix in ROLE_ACTIONS else None


def role_action_allowed(role: str | None, action: str | None) -> bool:
    return role in ROLE_ACTIONS and action in ROLE_ACTIONS[role]


def register_agent_team(kernel: str, agents: dict) -> dict:
    """Bind workflow Agent IDs to roles before any Kernel syscall; token is never logged."""
    token = os.environ.get("AIOS_ROLE_REGISTRATION_TOKEN", "")
    if not token:
        raise RuntimeError("AIOS_ROLE_REGISTRATION_TOKEN is required by the role ACL Kernel")
    registered = {}
    for role, agent in sorted(agents.items()):
        response = requests.post(kernel.rstrip("/") + "/integration/agents/register",
            headers={"X-Agent-Role-Token": token},
            json={"agent_id": agent.agent_id, "role": role}, timeout=10)
        response.raise_for_status()
        value = response.json()
        if value.get("registered") is not True or value.get("role") != role:
            raise RuntimeError("Kernel did not confirm Agent role registration")
        registered[agent.agent_id] = role
    return registered
