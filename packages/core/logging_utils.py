"""Structured, secret-redacting logging utilities."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]+")
_SECRET_PATTERNS = [
    re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE),
    re.compile(r"(gsk_)[A-Za-z0-9_-]{8,}"),
    re.compile(r"(postgres(?:ql)?://[^:\s]+:)([^@\s]+)(@)", re.IGNORECASE),
    re.compile(r"((?:api[_-]?key|token|secret|password)\s*[=:]\s*)([^\s,;\"']+)", re.IGNORECASE),
]
_REDACTED_KEYS = {
    "authorization",
    "api_key",
    "password",
    "password_hash",
    "secret",
    "session_token",
    "token",
    "signing_key",
    "database_url",
    "prompt",
    "raw_prompt",
    "evidence_text",
}


def sanitize_log_text(value: str, max_length: int = 500) -> str:
    cleaned = _CONTROL_CHARS.sub(" ", str(value))
    for pattern in _SECRET_PATTERNS:
        if pattern.groups == 3:
            cleaned = pattern.sub(r"\1[REDACTED]\3", cleaned)
        else:
            cleaned = pattern.sub(r"\1[REDACTED]", cleaned)
    return cleaned[:max_length]


def redact_mapping(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in data.items():
        if key.lower() in _REDACTED_KEYS:
            out[key] = "[REDACTED]"
        elif isinstance(value, dict):
            out[key] = redact_mapping(value)
        elif isinstance(value, str):
            out[key] = sanitize_log_text(value)
        else:
            out[key] = value
    return out


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": sanitize_log_text(record.getMessage(), max_length=1000),
        }
        extra_fields = getattr(record, "veridict_fields", None)
        if isinstance(extra_fields, dict):
            payload.update(redact_mapping(extra_fields))
        return json.dumps(payload, sort_keys=True, ensure_ascii=True, default=str)


def _resolve_formatter() -> logging.Formatter:
    """Pick the structured formatter (lazy import avoids a module cycle)."""
    try:
        from packages.core.config import get_settings
        from packages.core.structured_logging import (
            StructuredJsonFormatter,
            _TextFormatter,
            resolve_log_format,
        )

        fmt = resolve_log_format(get_settings().env)
    except Exception:  # noqa: BLE001 -- logging must never break imports
        return JsonLogFormatter()
    return StructuredJsonFormatter() if fmt == "json" else _TextFormatter()


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(_resolve_formatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


def log_event(logger: logging.Logger, message: str, **fields: Any) -> None:
    logger.info(message, extra={"veridict_fields": fields})
