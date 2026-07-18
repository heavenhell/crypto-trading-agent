"""Discover MCP tools and adapt async MCP calls to the synchronous graph."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

from langchain_core.tools import StructuredTool
from langchain_mcp_adapters.client import MultiServerMCPClient

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_AGENT_TOOLS = {
    "coingecko_market_overview",
    "defillama_protocol_overview",
    "defillama_chain_rankings",
    "context_recall",
}


def _run_async(coro):
    """Run a coroutine safely even if the caller thread already owns an event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    result: list[Any] = []
    errors: list[BaseException] = []

    def runner() -> None:
        try:
            result.append(asyncio.run(coro))
        except BaseException as exc:  # propagate the original MCP error
            errors.append(exc)

    thread = threading.Thread(target=runner, daemon=True)
    thread.start()
    thread.join()
    if errors:
        raise errors[0]
    return result[0]


def _connections() -> dict[str, dict[str, Any]]:
    connections: dict[str, dict[str, Any]] = {}
    if os.getenv("AGENT_ENABLE_MCP", "true").lower() in {"1", "true", "yes"}:
        connections["atlas"] = {
            "transport": "stdio",
            "command": sys.executable,
            "args": ["-m", "mcp_server.server"],
            "cwd": str(ROOT),
            "env": {**os.environ, "MCP_TRANSPORT": "stdio"},
        }
    raw = os.getenv("MCP_SERVERS_JSON", "").strip()
    if raw:
        configured = json.loads(raw)
        if not isinstance(configured, dict):
            raise ValueError("MCP_SERVERS_JSON must be a JSON object")
        connections.update(configured)
    return connections


def _sync_tool(tool) -> StructuredTool:
    def invoke_mcp(**kwargs):
        return _run_async(tool.ainvoke(kwargs))

    return StructuredTool.from_function(
        func=invoke_mcp,
        name=tool.name,
        description=(tool.description or "MCP tool") + " [via MCP]",
        args_schema=tool.args_schema,
    )


def load_agent_mcp_tools() -> list[StructuredTool]:
    connections = _connections()
    if not connections:
        return []
    client = MultiServerMCPClient(connections, handle_tool_errors=True)
    discovered = _run_async(client.get_tools())
    configured = os.getenv("MCP_AGENT_TOOL_ALLOWLIST", "").strip()
    allowlist = {name.strip() for name in configured.split(",") if name.strip()} or DEFAULT_AGENT_TOOLS
    return [_sync_tool(tool) for tool in discovered if tool.name in allowlist]
