from __future__ import annotations

from typing import Any

from orchestrator.models import ProtocolName


class ProtocolError(ValueError):
    """Raised when an agent envelope cannot be parsed."""


def build_mcp_call(call_id: str, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": call_id,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments},
    }


def build_mcp_result(call_id: str, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": call_id, "result": result}


def build_a2a_message(
    message_id: str,
    from_agent: str,
    to_agent: str,
    task_id: str,
    skill: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return {
        "protocol": "a2a",
        "message_id": message_id,
        "from_agent": from_agent,
        "to_agent": to_agent,
        "task": {"id": task_id, "skill": skill, "input": payload},
    }


def build_a2a_result(
    message_id: str,
    from_agent: str,
    to_agent: str,
    task_id: str,
    skill: str,
    result: dict[str, Any],
    status: str = "completed",
) -> dict[str, Any]:
    return {
        "protocol": "a2a",
        "message_id": message_id,
        "from_agent": from_agent,
        "to_agent": to_agent,
        "task": {"id": task_id, "skill": skill, "status": status},
        "result": result,
    }


def parse_agent_result(protocol: ProtocolName, envelope: dict[str, Any]) -> dict[str, Any]:
    if protocol == ProtocolName.MCP:
        if "result" not in envelope:
            raise ProtocolError("MCP response is missing result")
        return envelope["result"]
    if protocol == ProtocolName.A2A:
        if envelope.get("protocol") != "a2a" or "result" not in envelope:
            raise ProtocolError("A2A response is missing result")
        return envelope["result"]
    raise ProtocolError(f"unsupported protocol {protocol}")


def read_mcp_arguments(envelope: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    if envelope.get("method") != "tools/call":
        raise ProtocolError("MCP envelope must use tools/call")
    params = envelope.get("params") or {}
    return str(params.get("name", "")), dict(params.get("arguments") or {})


def read_a2a_input(envelope: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    if envelope.get("protocol") != "a2a":
        raise ProtocolError("A2A envelope must set protocol=a2a")
    task = envelope.get("task") or {}
    return str(task.get("id", "")), str(task.get("skill", "")), dict(task.get("input") or {})
