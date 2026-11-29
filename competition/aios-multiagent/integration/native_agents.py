"""Local AIOS Agent Factory entries for the four Consilium specialist roles."""
from __future__ import annotations

import os

from cerebrum.llm.apis import LLMQuery
from agents import send_aios_query


ROLE_NAMES = {"consilium/disk": "disk", "consilium/log": "log",
              "consilium/service": "service", "consilium/safety": "safety",
              "consilium/generalist": "generalist"}


class NativeQueryAgent:
    """One short-lived native factory Agent; its model syscall is scheduled by AIOS."""

    def __init__(self, agent_name: str):
        if agent_name not in ROLE_NAMES:
            raise ValueError("Agent name is not in the Consilium local registry")
        self.agent_name = agent_name
        self.role = ROLE_NAMES[agent_name]

    def run(self, task: dict):
        if not isinstance(task, dict) or task.get("role") != self.role:
            raise ValueError("Agent task role does not match its registered identity")
        agent_id = task.get("agent_id")
        kernel = task.get("kernel")
        operation = task.get("operation")
        if not isinstance(agent_id, str) or not isinstance(kernel, str):
            raise ValueError("Agent task is missing a valid identity or Kernel URL")
        if operation == "llm":
            query = task.get("query")
            if not isinstance(query, dict):
                raise ValueError("LLM Agent task has no Cerebrum query")
            result = send_aios_query(agent_id, LLMQuery(**query), kernel)
        elif operation == "tool":
            from cerebrum.tool.apis import call_tool
            tool_name, parameters = task.get("tool_name"), task.get("parameters")
            if tool_name != "threshcore/read_only" or not isinstance(parameters, dict):
                raise ValueError("Tool Agent task is outside the read-only tool contract")
            result = call_tool(agent_id, [{"name": tool_name, "parameters": parameters}], base_url=kernel)
        else:
            raise ValueError("Unsupported native Agent operation")
        return {"response": result, "agent_process_id": os.getpid(),
                "agent_name": self.agent_name, "role": self.role, "operation": operation}


def run_registered_agent(agent_name: str, task: dict):
    return NativeQueryAgent(agent_name).run(task)
