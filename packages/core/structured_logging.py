"""Structured logging: JSON formatter with trace/actor/tenant injection.

Every record emitted through :func:`get_logger` carries ``trace_id`` and
``span_id`` (from the active OpenTelemetry span, empty when telemetry is
off) plus ``actor_id``/``tenant_id`` from request-scoped contextvars set by
the auth layer. Secret redaction is delegated to ``logging_utils``.
"""

from __future__ import annotations

import json
import logging
import os
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

from packages.core.logging_utils import redact_mapping, sanitize_log_text

_actor_id: ContextVar[str | None] = ContextVar("veridict_actor_id", default=None)
_tenant_id: ContextVar[str | None] = ContextVar("veridict_tenant_id", default=None)


def set_log_context(actor_id: str | None = None,
                    tenant_id: str | None = None) -> None:
    """Bind actor/tenant to the current context (called per-request)."""
    if actor_id is not None:
        _actor_id.set(actor_id)
    if tenant_id is not None:
        _tenant_id.set(tenant_id)


def clear_log_context() -> None:
    _actor_id.set(None)
    _tenant_id.set(None)


def _otel_ids() -> tuple[str | None, str | None]:
    try:
        from opentelemetry import trace

        span = trace.get_current_span()
        ctx = span.get_span_context()
        if ctx is None or not ctx.is_valid:
            return None, None
        return format(ctx.trace_id, "032x"), format(ctx.span_id, "016x")
    except Exception:  # noqa: BLE001 -- telemetry must never break logging
        return None, None


class StructuredJsonFormatter(logging.Formatter):
    """One-line JSON logs with trace/actor/tenant fields."""

    def format(self, record: logging.LogRecord) -> str:
        trace_id, span_id = _otel_ids()
        payload: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": sanitize_log_text(record.getMessage(), max_length=1000),
            "trace_id": trace_id,
            "span_id": span_id,
            "actor_id": _actor_id.get(),
            "tenant_id": _tenant_id.get(),
        }
        extra_fields = getattr(record, "veridict_fields", None)
        if isinstance(extra_fields, dict):
            payload.update(redact_mapping(extra_fields))
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, sort_keys=True, ensure_ascii=True, default=str)


class _TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        trace_id, span_id = _otel_ids()
        base = (
            f"{datetime.now(timezone.utc).isoformat()} {record.levelname} "
            f"{record.name} trace={trace_id or '-'} span={span_id or '-'} "
            f"actor={_actor_id.get() or '-'} tenant={_tenant_id.get() or '-'} "
            f"{sanitize_log_text(record.getMessage(), max_length=1000)}"
        )
        if record.exc_info:
            base += "\n" + self.formatException(record.exc_info)
        return base


def resolve_log_format(env: str) -> str:
    """VERIDICT_LOG_FORMAT=json|text; default json in prod, text in dev."""
    raw = os.getenv("VERIDICT_LOG_FORMAT", "").strip().lower()
    if raw in {"json", "text"}:
        return raw
    return "json" if env == "production" else "text"


def configure_logging(env: str) -> None:
    """Attach the structured formatter to the veridict logger tree."""
    fmt = resolve_log_format(env)
    formatter: logging.Formatter = (
        StructuredJsonFormatter() if fmt == "json" else _TextFormatter()
    )
    roots = [logging.getLogger(n) for n in ("veridict", "packages", "services")]
    # Also restyle loggers already created under these trees (e.g. by
    # get_logger at import time) so every line carries the same fields.
    for name, logger in logging.root.manager.loggerDict.items():
        if isinstance(logger, logging.Logger) and name.startswith(
            ("veridict", "packages", "services")
        ) and all(logger is not r for r in roots):
            for h in logger.handlers:
                h.setFormatter(formatter)
    for logger in roots:
        if not logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(formatter)
            logger.addHandler(handler)
        else:
            for h in logger.handlers:
                h.setFormatter(formatter)
        logger.setLevel(logging.INFO)
