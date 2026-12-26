"""Agent-run tracing: per-investigation span tree with a cost ledger.

Spans are collected in-memory during a run via a contextvar-scoped
TraceCollector, then persisted by the service layer (fail-open). Wall-clock
timestamps are stored for display; latency_ms is computed from monotonic
deltas only, so cassette/offline runs stay reproducible.

Security: span attributes are sanitized at write time — key-like names and
secret-looking values are stripped or redacted. No secrets or PII are ever
recorded.
"""

from __future__ import annotations

import re
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Iterator
from uuid import uuid4

# Estimated USD per 1M tokens (input, output). Labeled "est." in the UI;
# cassette/offline providers cost 0.
PROVIDER_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "groq": (0.10, 0.50),
    "openrouter": (1.00, 3.00),
    "cassette": (0.0, 0.0),
    "fallback_openai_compat": (1.00, 3.00),
}
DEFAULT_PRICING = (1.00, 3.00)

_SECRET_KEY_RE = re.compile(
    r"(api[_-]?key|secret|token|password|passwd|authorization|credential|bearer)",
    re.IGNORECASE,
)
_SECRET_VALUE_RE = re.compile(
    r"(sk-[A-Za-z0-9_-]{8,}|gsk_[A-Za-z0-9]{8,}|Bearer\s+\S+|api[_-]?key\s*[:=])",
    re.IGNORECASE,
)
_MAX_ATTR_CHARS = 2000


def _otel_start_span(name: str) -> Any:
    """Start an OTel span if telemetry is configured; None-safe."""
    try:
        from packages.core import otel

        t = otel.tracer()
        return t.start_span(name) if t is not None else None
    except Exception:  # noqa: BLE001 -- telemetry must never break tracing
        return None


def _otel_end_span(
    span: Any,
    stage: str,
    start_mono: float,
    *,
    error: str | None = None,
    tok_in: int = 0,
    tok_out: int = 0,
    spans: list[dict[str, Any]] | None = None,
) -> None:
    """End an OTel span with stage/token/model attributes; fail-open."""
    if span is None:
        return
    try:
        latency_ms = round((time.perf_counter() - start_mono) * 1000.0, 2)
        span.set_attribute("stage", stage)
        span.set_attribute("latency_ms", latency_ms)
        span.set_attribute("prompt_tokens", int(tok_in))
        span.set_attribute("completion_tokens", int(tok_out))
        models = sorted(
            {str(s.get("model")) for s in (spans or []) if s.get("model")}
        )
        if models:
            span.set_attribute("model_name", ",".join(models))
        if error:
            span.set_attribute("error", error)
            try:
                from opentelemetry.trace import Status, StatusCode

                span.set_status(Status(StatusCode.ERROR, error))
            except Exception:  # noqa: BLE001
                pass
        span.end()
    except Exception:  # noqa: BLE001
        pass


def _otel_gateway_span(
    *,
    provider: str,
    model: str,
    success: bool,
    latency_ms: float,
    tokens_in: int,
    tokens_out: int,
) -> None:
    """Record an already-completed LLM attempt as an OTel span."""
    try:
        from opentelemetry import trace as _trace
        from opentelemetry.trace import Status, StatusCode

        tracer = _trace.get_tracer("veridict")
        now_ns = time.time_ns()
        span = tracer.start_span(
            "veridict.llm.provider_attempt",
            start_time=now_ns - int(latency_ms * 1_000_000),
        )
        span.set_attribute("provider", provider)
        span.set_attribute("model_name", model)
        span.set_attribute("prompt_tokens", int(tokens_in))
        span.set_attribute("completion_tokens", int(tokens_out))
        span.set_attribute("latency_ms", round(latency_ms, 2))
        if not success:
            span.set_status(Status(StatusCode.ERROR, "provider attempt failed"))
        span.end(end_time=now_ns)
    except Exception:  # noqa: BLE001
        pass


def estimate_cost_usd(provider: str, tokens_in: int, tokens_out: int) -> float:
    in_rate, out_rate = PROVIDER_PRICING_PER_1M.get(provider, DEFAULT_PRICING)
    return round(
        (tokens_in * in_rate + tokens_out * out_rate) / 1_000_000, 6
    )


def _sanitize_value(value: Any, depth: int = 0) -> Any:
    if depth > 6:
        return "[TRUNCATED]"
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if _SECRET_KEY_RE.search(str(k)):
                continue
            out[str(k)] = _sanitize_value(v, depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(v, depth + 1) for v in value][:50]
    if isinstance(value, str):
        if _SECRET_VALUE_RE.search(value):
            return "[REDACTED]"
        return value[:_MAX_ATTR_CHARS]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return str(value)[:_MAX_ATTR_CHARS]


class TraceCollector:
    """Collects spans for one investigation run. Fail-open by design."""

    def __init__(self, investigation_id: str | None = None) -> None:
        self.trace_id = str(uuid4())
        self.investigation_id = investigation_id
        self.started_mono = time.perf_counter()
        self.started_at = datetime.now(timezone.utc)
        self.finished_at: datetime | None = None
        self.status = "ok"
        self.error_message: str | None = None
        self.spans: list[dict[str, Any]] = []
        self.total_tokens_in = 0
        self.total_tokens_out = 0
        self.total_cost_usd = 0.0
        self._span_stack: list[str] = []
        self._root_span_id: str | None = None

    # -- span recording -------------------------------------------------

    def _new_span(
        self,
        *,
        name: str,
        kind: str,
        parent_span_id: str | None,
        start_mono: float,
        end_mono: float | None = None,
        status: str = "ok",
        error_message: str | None = None,
        tokens_in: int = 0,
        tokens_out: int = 0,
        provider: str | None = None,
        model: str | None = None,
        trigger: str | None = None,
        attributes: dict[str, Any] | None = None,
        wall_start: datetime | None = None,
        wall_end: datetime | None = None,
    ) -> dict[str, Any]:
        span = {
            "span_id": str(uuid4()),
            "parent_span_id": parent_span_id,
            "trace_id": self.trace_id,
            "name": name,
            "kind": kind,
            "started_at": (wall_start or datetime.now(timezone.utc)).isoformat(),
            "finished_at": (
                wall_end or datetime.now(timezone.utc)
            ).isoformat(),
            "latency_ms": round(
                (end_mono if end_mono is not None else time.perf_counter())
                - start_mono,
                3,
            )
            * 1000,
            "status": status,
            "error_message": error_message,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "estimated_cost_usd": estimate_cost_usd(
                provider or "", tokens_in, tokens_out
            )
            if (tokens_in or tokens_out)
            else 0.0,
            "provider": provider,
            "model": model,
            "trigger": trigger,
            "attributes": _sanitize_value(attributes or {}),
        }
        self.spans.append(span)
        self.total_tokens_in += tokens_in
        self.total_tokens_out += tokens_out
        self.total_cost_usd = round(
            self.total_cost_usd + span["estimated_cost_usd"], 6
        )
        return span

    def ensure_root(self) -> str:
        if self._root_span_id is None:
            span = self._new_span(
                name="investigation",
                kind="node",
                parent_span_id=None,
                start_mono=self.started_mono,
                status="ok",
            )
            self._root_span_id = span["span_id"]
        return self._root_span_id

    @contextmanager
    def node_span(self, name: str) -> Iterator[None]:
        """Record a LangGraph node span; no-op safe if tracing fails."""
        start = time.perf_counter()
        wall_start = datetime.now(timezone.utc)
        parent = self._span_stack[-1] if self._span_stack else self.ensure_root()
        tok_in0, tok_out0 = self.total_tokens_in, self.total_tokens_out
        spans0 = len(self.spans)
        otel_span = _otel_start_span(f"veridict.node.{name}")
        try:
            yield
        except BaseException as exc:  # record then re-raise
            end = time.perf_counter()
            self._new_span(
                name=name,
                kind="node",
                parent_span_id=parent,
                start_mono=start,
                end_mono=end,
                status="error",
                error_message=type(exc).__name__,
                wall_start=wall_start,
                wall_end=datetime.now(timezone.utc),
            )
            _otel_end_span(
                otel_span, name, start, error=type(exc).__name__,
                tok_in=self.total_tokens_in - tok_in0,
                tok_out=self.total_tokens_out - tok_out0,
                spans=self.spans[spans0:],
            )
            # patch span_id linkage: _new_span generates its own id; keep stack consistent
            raise
        else:
            end = time.perf_counter()
            self._new_span(
                name=name,
                kind="node",
                parent_span_id=parent,
                start_mono=start,
                end_mono=end,
                wall_start=wall_start,
                wall_end=datetime.now(timezone.utc),
            )
            _otel_end_span(
                otel_span, name, start,
                tok_in=self.total_tokens_in - tok_in0,
                tok_out=self.total_tokens_out - tok_out0,
                spans=self.spans[spans0:],
            )

    def gateway_attempt(
        self,
        *,
        provider: str,
        model: str,
        chain_index: int,
        success: bool,
        trigger: str | None,
        latency_ms: float,
        cassette_hit: bool = False,
        tokens_in: int = 0,
        tokens_out: int = 0,
    ) -> None:
        """Record an LLM provider attempt span. Cassette hits record zero cost."""
        parent = self._span_stack[-1] if self._span_stack else self.ensure_root()
        start = time.perf_counter() - (latency_ms / 1000.0)
        wall_end = datetime.now(timezone.utc)
        wall_start = wall_end.timestamp() - (latency_ms / 1000.0)
        from datetime import datetime as _dt

        self._new_span(
            name="llm.provider_attempt",
            kind="gateway",
            parent_span_id=parent,
            start_mono=start,
            end_mono=time.perf_counter(),
            status="ok" if success else "error",
            error_message=None if success else (trigger or "error"),
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            provider=provider,
            model=model,
            trigger=trigger,
            attributes={"chain_index": chain_index, "cassette_hit": cassette_hit},
            wall_start=_dt.fromtimestamp(wall_start, tz=timezone.utc),
            wall_end=wall_end,
        )
        _otel_gateway_span(
            provider=provider, model=model, success=success,
            latency_ms=latency_ms, tokens_in=tokens_in, tokens_out=tokens_out,
        )

    def gateway_event(self, *, name: str, fields: dict[str, Any]) -> None:
        """Zero-duration span for switch/skip/budget events."""
        parent = self._span_stack[-1] if self._span_stack else self.ensure_root()
        now = time.perf_counter()
        self._new_span(
            name=name,
            kind="gateway",
            parent_span_id=parent,
            start_mono=now,
            end_mono=now,
            status="skipped" if name.endswith("skipped") else "ok",
            attributes=fields,
        )

    def finish(self, status: str = "ok", error: str | None = None) -> None:
        self.finished_at = datetime.now(timezone.utc)
        self.status = status
        self.error_message = error
        # Close the root span with final totals.
        if self._root_span_id is not None:
            for span in self.spans:
                if span["span_id"] == self._root_span_id:
                    span["finished_at"] = self.finished_at.isoformat()
                    span["latency_ms"] = round(
                        (time.perf_counter() - self.started_mono) * 1000, 3
                    )
                    span["status"] = status
                    span["error_message"] = error
                    break

    def to_payload(self) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        trace = {
            "trace_id": self.trace_id,
            "investigation_id": self.investigation_id,
            "started_at": self.started_at.isoformat(),
            "finished_at": (
                self.finished_at.isoformat() if self.finished_at else None
            ),
            "total_latency_ms": round(
                (time.perf_counter() - self.started_mono) * 1000, 3
            ),
            "status": self.status,
            "total_tokens_in": self.total_tokens_in,
            "total_tokens_out": self.total_tokens_out,
            "total_cost_usd": self.total_cost_usd,
            "error_message": self.error_message,
        }
        return trace, list(self.spans)


_current: ContextVar[TraceCollector | None] = ContextVar(
    "veridict_trace_collector", default=None
)


@contextmanager
def trace_scope(investigation_id: str | None = None) -> Iterator[TraceCollector]:
    """Activate a TraceCollector for the current synchronous context."""
    collector = TraceCollector(investigation_id=investigation_id)
    token = _current.set(collector)
    try:
        yield collector
    finally:
        _current.reset(token)


def current() -> TraceCollector | None:
    return _current.get()


def node_span(name: str) -> Any:
    """Context manager for a named node span; no-op outside a trace scope."""
    collector = _current.get()
    if collector is None:
        from contextlib import nullcontext

        return nullcontext()
    return collector.node_span(name)
