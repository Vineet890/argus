"""Unit tests for structured logging: JSON shape, trace/actor injection."""

from __future__ import annotations

import json
import logging

from packages.core import structured_logging as sl
from packages.core.logging_utils import get_logger


def _record(msg: str = "hello") -> logging.LogRecord:
    return logging.LogRecord(
        name="veridict.test", level=logging.INFO, pathname=__file__,
        lineno=1, msg=msg, args=(), exc_info=None,
    )


def test_json_formatter_emits_required_fields() -> None:
    fmt = sl.StructuredJsonFormatter()
    out = json.loads(fmt.format(_record("test message")))
    for key in ("ts", "level", "logger", "message", "trace_id",
                "span_id", "actor_id", "tenant_id"):
        assert key in out
    assert out["message"] == "test message"
    assert out["level"] == "INFO"


def test_actor_tenant_injected_from_context() -> None:
    sl.set_log_context(actor_id="u-42", tenant_id="t-9")
    try:
        fmt = sl.StructuredJsonFormatter()
        out = json.loads(fmt.format(_record()))
        assert out["actor_id"] == "u-42"
        assert out["tenant_id"] == "t-9"
    finally:
        sl.clear_log_context()


def test_trace_ids_none_without_active_span() -> None:
    fmt = sl.StructuredJsonFormatter()
    out = json.loads(fmt.format(_record()))
    # No SDK span active in unit context -> fields present but null.
    assert out["trace_id"] is None
    assert out["span_id"] is None


def test_text_formatter_contains_ids() -> None:
    fmt = sl._TextFormatter()
    line = fmt.format(_record("plain"))
    assert "trace=" in line and "actor=" in line and "tenant=" in line
    assert "plain" in line


def test_log_format_resolution() -> None:
    assert sl.resolve_log_format("production") == "json"
    assert sl.resolve_log_format("development") == "text"


def test_get_logger_uses_structured_formatter(
    monkeypatch,
) -> None:
    monkeypatch.setenv("VERIDICT_LOG_FORMAT", "json")
    logger = get_logger("veridict.test.unique2")
    assert logger.handlers
    assert isinstance(
        logger.handlers[0].formatter, sl.StructuredJsonFormatter
    )


def test_secrets_redacted_in_json_output() -> None:
    fmt = sl.StructuredJsonFormatter()
    rec = _record("token=abc123secretvalue")
    rec.veridict_fields = {"api_key": "sk-should-be-redacted"}
    out = json.loads(fmt.format(rec))
    assert out["api_key"] == "[REDACTED]"
