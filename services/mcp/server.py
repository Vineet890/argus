"""Least-privilege stdio MCP server (JSON-RPC 2.0) backed by ToolRegistry.

Security posture:
- Local stdio transport only (no unauthenticated HTTP listener).
- Defaults to least-privilege `viewer` role from environment.
- Reuses exact same ToolRegistry Pydantic validation, RBAC, and audit path.
- Strict JSON-RPC request/ID/method validation, output byte cap, and secret redaction.
- Never exposes approval, policy mutation, audit mutation, SQL, shell,
  filesystem, arbitrary URL fetch, credential read, or trading tools.
- Never writes secrets or tokens to stdout/stderr.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

from dotenv import load_dotenv

from packages.core.contracts import Actor, Role
from packages.core.logging_utils import sanitize_log_text
from packages.core.service import InvestigationService
from packages.core.tools import (
    ToolAccessDenied,
    ToolBudgetExceeded,
    ToolNotFoundError,
    ToolRegistry,
)

load_dotenv()

MCP_PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "veridict-mcp", "version": "0.2.0"}
_MAX_LINE_BYTES = 65536
_MAX_OUTPUT_BYTES = 65536
_ALLOWED_METHODS = frozenset(
    {"initialize", "notifications/initialized", "ping", "tools/list", "tools/call"}
)


def actor_from_env() -> Actor:
    actor_id = os.getenv("VERIDICT_MCP_ACTOR_ID", "mcp-local-viewer").strip() or "mcp-local-viewer"
    raw_role = os.getenv("VERIDICT_MCP_ROLE", "viewer").strip().lower()
    tenant_id = os.getenv("VERIDICT_MCP_TENANT_ID", "default").strip() or "default"
    role = Role(raw_role)
    return Actor(
        actor_id=actor_id,
        actor_type="mcp_client",
        role=role,
        tenant_id=tenant_id,
    )


def _valid_request_id(req_id: Any) -> bool:
    return req_id is None or (isinstance(req_id, (str, int)) and not isinstance(req_id, bool))


def handle_rpc_request(
    message: dict[str, Any],
    *,
    registry: ToolRegistry,
    actor: Actor,
) -> dict[str, Any] | None:
    if message.get("jsonrpc") not in {None, "2.0"}:
        return {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32600, "message": "Invalid JSON-RPC version"},
        }
    req_id = message.get("id")
    if not _valid_request_id(req_id):
        return {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32600, "message": "Invalid request id type"},
        }
    method = message.get("method")
    if not isinstance(method, str) or method not in _ALLOWED_METHODS:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": "Method not found"},
        }
    params = message.get("params") or {}
    if not isinstance(params, dict):
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32602, "message": "Invalid params type"},
        }

    if method == "notifications/initialized":
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        tools = [
            {
                "name": t["name"],
                "description": t["description"],
                "inputSchema": t["inputSchema"],
            }
            for t in registry.list_tools(actor)
        ]
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}}

    name = params.get("name")
    arguments = params.get("arguments") or {}
    if not isinstance(name, str) or not isinstance(arguments, dict):
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32602, "message": "Invalid tool call parameters"},
        }
    try:
        result = registry.call(name, arguments, actor, scope_id=f"mcp:{actor.actor_id}")
        encoded = json.dumps(result, sort_keys=True, default=str)
        if len(encoded.encode("utf-8")) > _MAX_OUTPUT_BYTES:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": "Output exceeded maximum size limit"}],
                    "isError": True,
                },
            }
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "text", "text": encoded}],
                "isError": False,
            },
        }
    except (
        ToolNotFoundError,
        ToolAccessDenied,
        ToolBudgetExceeded,
        ValueError,
        TimeoutError,
        KeyError,
        PermissionError,
    ) as exc:
        safe_msg = sanitize_log_text(f"{type(exc).__name__}: {exc}", max_length=250)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "text", "text": safe_msg}],
                "isError": True,
            },
        }


def serve_stdio() -> None:
    actor = actor_from_env()
    if os.getenv("DATABASE_URL") and os.getenv("VERIDICT_ENV", "development").lower() != "test":
        service = InvestigationService.from_postgres()
    else:
        service = InvestigationService()
    registry = service.build_tool_registry()

    for raw_line in sys.stdin:
        if len(raw_line.encode("utf-8")) > _MAX_LINE_BYTES:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Request exceeds maximum size"},
            }
            sys.stdout.write(json.dumps(err) + "\n")
            sys.stdout.flush()
            continue
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            if not isinstance(msg, dict):
                raise ValueError("JSON-RPC message must be an object")
        except ValueError:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            }
            sys.stdout.write(json.dumps(err) + "\n")
            sys.stdout.flush()
            continue

        reply = handle_rpc_request(msg, registry=registry, actor=actor)
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    serve_stdio()
