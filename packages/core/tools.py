"""Static, least-privilege tool registry with Pydantic validation and RBAC."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from packages.core.contracts import ROLE_RANK, Actor, Role


class ToolAccessDenied(PermissionError):
    """Raised when an actor lacks role permission for a tool."""


class ToolNotFoundError(KeyError):
    """Raised when a caller requests an unregistered or forbidden tool name."""


class ToolBudgetExceeded(RuntimeError):
    """Raised when a workflow exceeds its maximum tool-call budget."""


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    min_role: Role
    read_only: bool
    timeout_seconds: float
    handler: Callable[[Actor, BaseModel], dict[str, Any]]

    def json_schema(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "readOnly": self.read_only,
            "minRole": self.min_role.value,
            "inputSchema": self.input_model.model_json_schema(),
        }


# Explicitly prohibited tool names (defense in depth — never allowed to register).
FORBIDDEN_TOOL_NAMES = frozenset(
    {
        "execute_sql",
        "run_shell",
        "bash",
        "powershell",
        "read_file",
        "write_file",
        "fetch_url",
        "approve_decision",
        "reject_decision",
        "mutate_policy",
        "update_audit",
        "delete_audit",
        "place_order",
        "execute_trade",
        "transfer_funds",
        "get_credentials",
        "manage_users",
    }
)


class SearchEvidenceArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=300)
    ticker: str | None = Field(default=None, max_length=16)
    top_k: int = Field(default=3, ge=1, le=10)


class GetInvestigationArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    investigation_id: str = Field(min_length=1, max_length=128)


class GetDecisionSummaryArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    investigation_id: str = Field(min_length=1, max_length=128)


class VerifyAuditChainArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ListOpenInvestigationsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status_filter: Literal["PENDING_APPROVAL", "MORE_EVIDENCE_REQUESTED", "OPEN"] = (
        "OPEN"
    )
    limit: int = Field(default=20, ge=1, le=50)


class ReplayDecisionArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    investigation_id: str = Field(min_length=1, max_length=128)
    mode: str = Field(default="exact", pattern="^(exact|re_evaluate)$")


class SubmitEventArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    headline: str = Field(min_length=1, max_length=500)
    asset_class: str = Field(default="Equities", min_length=1, max_length=64)
    sentiment_score: float = Field(default=0.0, ge=-1.0, le=1.0)
    source_id: str = Field(default="mcp", min_length=1, max_length=128)


class ToolRegistry:
    def __init__(
        self,
        *,
        max_calls_per_scope: int = 6,
        audit_hook: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self._tools: dict[str, ToolSpec] = {}
        self._max_calls = max_calls_per_scope
        self._audit_hook = audit_hook
        self._lock = threading.Lock()
        self._scope_counts: dict[str, int] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.name in FORBIDDEN_TOOL_NAMES:
            raise ValueError(f"Tool name {spec.name!r} is explicitly forbidden")
        self._tools[spec.name] = spec

    def list_tools(self, actor: Actor | None = None) -> list[dict[str, Any]]:
        specs = self._tools.values()
        if actor is not None:
            specs = [
                s for s in specs if ROLE_RANK[actor.role] >= ROLE_RANK[s.min_role]
            ]
        return [s.json_schema() for s in sorted(specs, key=lambda s: s.name)]

    def call(
        self,
        name: str,
        arguments: dict[str, Any],
        actor: Actor,
        *,
        scope_id: str = "default",
    ) -> dict[str, Any]:
        spec = self._tools.get(name)
        if spec is None:
            raise ToolNotFoundError(f"Unknown or disallowed tool: {name}")

        if ROLE_RANK[actor.role] < ROLE_RANK[spec.min_role]:
            if self._audit_hook:
                self._audit_hook(
                    {
                        "event_type": "tool.denied",
                        "tool": name,
                        "actor_id": actor.actor_id,
                        "actor_role": actor.role.value,
                    }
                )
            raise ToolAccessDenied(
                f"Role {actor.role.value!r} cannot invoke tool {name!r}"
            )

        with self._lock:
            count = self._scope_counts.get(scope_id, 0)
            if count >= self._max_calls:
                raise ToolBudgetExceeded(
                    f"Tool call budget ({self._max_calls}) exceeded for scope {scope_id!r}"
                )
            self._scope_counts[scope_id] = count + 1

        try:
            validated = spec.input_model.model_validate(arguments)
        except ValidationError as exc:
            raise ValueError(f"Invalid arguments for tool {name!r}: {exc}") from exc

        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(spec.handler, actor, validated)
            try:
                result = future.result(timeout=spec.timeout_seconds)
            except FutureTimeout as exc:
                raise TimeoutError(
                    f"Tool {name!r} timed out after {spec.timeout_seconds}s"
                ) from exc

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        if self._audit_hook:
            self._audit_hook(
                {
                    "event_type": "tool.invoked",
                    "tool": name,
                    "actor_id": actor.actor_id,
                    "actor_role": actor.role.value,
                    "read_only": spec.read_only,
                    "duration_ms": duration_ms,
                }
            )
        return result

    def reset_budget(self, scope_id: str | None = None) -> None:
        with self._lock:
            if scope_id is None:
                self._scope_counts.clear()
            else:
                self._scope_counts.pop(scope_id, None)
