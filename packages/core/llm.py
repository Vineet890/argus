"""Resilient LLM provider gateway with bounded retry, circuit breaker, and fallback.

This module is the ONLY layer allowed to communicate with external LLM providers.
It enforces timeouts, response-size limits, prompt limits, rate limits, safe
logging, and explicit fallback labels (never silent model switches).
"""

from __future__ import annotations

import json
import os
import random
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import httpx
from dotenv import load_dotenv

from packages.core.config import get_settings
from packages.core.logging_utils import get_logger, log_event, sanitize_log_text
from packages.core.metrics import METRICS
from packages.core.net_security import (
    UnsafeURLError,
    fetch_allowlisted_bytes,
    post_allowlisted_json,
    validate_outbound_url,
)

load_dotenv()

logger = get_logger("argus.llm")

GROQ_ALLOWED_HOSTS = frozenset({"api.groq.com"})
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"
DEFAULT_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")


class LLMError(Exception):
    """Sanitized gateway error (never contains API keys or raw headers)."""


class CircuitOpenError(LLMError):
    """Raised when a provider circuit breaker is open."""


class RateLimitError(LLMError):
    """Raised when local per-provider rate limit is exhausted."""


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    prompt_version: str = "severity-v1.0"
    schema_version: str = "1.0"
    latency_ms: float = 0.0
    usage: dict[str, Any] = field(default_factory=dict)
    fallback_used: bool = False
    fallback_reason: str | None = None
    cassette_hit: bool = False


class _CircuitBreaker:
    def __init__(self, failure_threshold: int, cooldown_seconds: float) -> None:
        self._threshold = failure_threshold
        self._cooldown = cooldown_seconds
        self._failures = 0
        self._opened_at: float | None = None
        self._lock = threading.Lock()

    def check(self) -> None:
        with self._lock:
            if self._opened_at is None:
                return
            if time.monotonic() - self._opened_at >= self._cooldown:
                # Half-open: allow one probe call.
                self._opened_at = None
                self._failures = max(self._failures - 1, 0)
                return
            raise CircuitOpenError("Provider circuit breaker is open")

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_at = None

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._failures >= self._threshold:
                self._opened_at = time.monotonic()


class _SlidingRateLimiter:
    def __init__(self, max_per_minute: int) -> None:
        self._max = max_per_minute
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        now = time.monotonic()
        with self._lock:
            while self._calls and now - self._calls[0] >= 60.0:
                self._calls.popleft()
            if len(self._calls) >= self._max:
                raise RateLimitError("Local LLM gateway rate limit exceeded")
            self._calls.append(now)


_BREAKERS: dict[str, _CircuitBreaker] = {}
_LIMITERS: dict[str, _SlidingRateLimiter] = {}
_STATE_LOCK = threading.Lock()


def _get_breaker(provider: str) -> _CircuitBreaker:
    cfg = get_settings()
    with _STATE_LOCK:
        if provider not in _BREAKERS:
            _BREAKERS[provider] = _CircuitBreaker(
                cfg.llm_circuit_failures, cfg.llm_circuit_cooldown_seconds
            )
        return _BREAKERS[provider]


def _get_limiter(provider: str) -> _SlidingRateLimiter:
    cfg = get_settings()
    with _STATE_LOCK:
        if provider not in _LIMITERS:
            _LIMITERS[provider] = _SlidingRateLimiter(cfg.llm_rate_limit_per_min)
        return _LIMITERS[provider]


def reset_gateway_state() -> None:
    """Clear breakers and rate-limiter windows (used by unit tests)."""
    with _STATE_LOCK:
        _BREAKERS.clear()
        _LIMITERS.clear()


def _provider_config(provider: str) -> tuple[str, str, frozenset[str]]:
    if provider == "groq":
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise LLMError("GROQ_API_KEY is missing. Add it to your .env file.")
        return GROQ_URL, api_key, GROQ_ALLOWED_HOSTS
    if provider == "fallback_openai_compat":
        cfg = get_settings()
        api_key = os.getenv("LLM_FALLBACK_API_KEY")
        url = (os.getenv("LLM_FALLBACK_URL") or cfg.llm_fallback_url or "").strip()
        allowed_hosts = frozenset(
            h.strip().lower()
            for h in (
                (os.getenv("LLM_FALLBACK_ALLOWED_HOSTS") or "").split(",")
                if os.getenv("LLM_FALLBACK_ALLOWED_HOSTS")
                else cfg.llm_fallback_allowed_hosts
            )
            if h.strip()
        )
        if not api_key or not url or not allowed_hosts:
            raise LLMError(
                "Fallback provider requires LLM_FALLBACK_API_KEY, LLM_FALLBACK_URL, "
                "and explicit LLM_FALLBACK_ALLOWED_HOSTS."
            )
        try:
            validate_outbound_url(url, allowed_hosts, check_dns=False)
        except UnsafeURLError as exc:
            raise LLMError(f"Fallback provider URL rejected: {exc}") from exc
        return url, api_key, allowed_hosts
    raise LLMError(f"Unsupported LLM provider: {provider}")


def _post_with_retries(
    *,
    provider: str,
    model: str,
    prompt: str,
    system: str,
    temperature: float,
    timeout_seconds: float,
    max_retries: int,
    max_response_bytes: int,
    response_format: dict[str, Any] | None = None,
    transport: Any | None = None,
) -> tuple[str, dict[str, Any]]:
    url, api_key, allowed_hosts = _provider_config(provider)
    breaker = _get_breaker(provider)
    limiter = _get_limiter(provider)

    breaker.check()
    limiter.acquire()

    messages: list[dict[str, str]] = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": get_settings().llm_max_tokens,
    }
    if response_format:
        body["response_format"] = response_format

    payload_bytes = json.dumps(body).encode("utf-8")
    req_headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    last_error: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            status_code, _resp_headers, raw_bytes = post_allowlisted_json(
                url,
                payload_bytes=payload_bytes,
                allowed_hosts=allowed_hosts,
                headers=req_headers,
                timeout_seconds=timeout_seconds,
                max_bytes=max_response_bytes,
                transport=transport,
                check_dns=(transport is None),
            )
        except UnsafeURLError as exc:
            # Never retry SSRF/allowlist/redirect violations and never forward credentials.
            breaker.record_failure()
            raise LLMError(f"{provider} request blocked by outbound policy: {exc}") from exc
        except ValueError as exc:
            breaker.record_failure()
            raise LLMError(f"{provider} response rejected: {exc}") from exc
        except (httpx.TimeoutException, httpx.ConnectError, httpx.ReadError, OSError) as exc:
            last_error = exc
            if attempt < max_retries:
                backoff = (0.25 * (2**attempt)) + random.uniform(0.0, 0.1)
                time.sleep(backoff)
                continue
            breaker.record_failure()
            raise LLMError(
                f"{provider} request failed after {attempt + 1} attempts: {type(exc).__name__}"
            ) from exc

        if status_code in {429, 500, 502, 503, 504}:
            last_error = LLMError(
                f"{provider} returned transient status {status_code}"
            )
            if attempt < max_retries:
                backoff = (0.25 * (2**attempt)) + random.uniform(0.0, 0.1)
                time.sleep(backoff)
                continue
            breaker.record_failure()
            raise LLMError(
                f"{provider} returned {status_code} after retries"
            )

        if status_code != 200:
            # Non-retryable client error (e.g., 400/401/403).
            breaker.record_failure()
            err_text = raw_bytes.decode("utf-8", errors="replace")
            raise LLMError(
                f"{provider} returned {status_code}: "
                f"{sanitize_log_text(err_text, max_length=160)}"
            )

        if len(raw_bytes) > max_response_bytes:
            breaker.record_failure()
            raise LLMError(
                f"{provider} response exceeded {max_response_bytes} byte limit"
            )

        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
            text = payload["choices"][0]["message"]["content"]
            if not isinstance(text, str):
                raise ValueError("choice message content is not a string")
            usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            breaker.record_failure()
            raise LLMError(f"{provider} returned malformed response envelope") from exc

        breaker.record_success()
        return text, usage

    breaker.record_failure()
    raise LLMError(f"{provider} exhausted retries: {last_error}")


def complete_response(
    prompt: str,
    system: str = "",
    model: str | None = None,
    temperature: float = 0.0,
    *,
    prompt_version: str = "severity-v1.0",
    schema_version: str = "1.0",
    response_format: dict[str, Any] | None = None,
    transport: Any | None = None,
) -> LLMResponse:
    """Call primary provider, optionally routing to an explicitly configured fallback."""
    cfg = get_settings()
    if len(prompt) + len(system) > cfg.llm_max_prompt_chars:
        raise LLMError(
            f"Prompt size exceeds gateway limit ({cfg.llm_max_prompt_chars} chars)"
        )

    primary_provider = cfg.llm_primary_provider
    primary_model = model or cfg.llm_primary_model
    started = time.perf_counter()

    try:
        text, usage = _post_with_retries(
            provider=primary_provider,
            model=primary_model,
            prompt=prompt,
            system=system,
            temperature=temperature,
            timeout_seconds=cfg.llm_timeout_seconds,
            max_retries=cfg.llm_max_retries,
            max_response_bytes=cfg.llm_max_response_bytes,
            response_format=response_format,
            transport=transport,
        )
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        METRICS.inc("llm.requests.ok")
        METRICS.observe_ms("llm.latency_ms", latency_ms)
        log_event(
            logger,
            "llm.complete.ok",
            provider=primary_provider,
            model=primary_model,
            prompt_version=prompt_version,
            latency_ms=latency_ms,
            fallback_used=False,
        )
        return LLMResponse(
            text=text,
            provider=primary_provider,
            model=primary_model,
            prompt_version=prompt_version,
            schema_version=schema_version,
            latency_ms=latency_ms,
            usage=usage,
            fallback_used=False,
        )
    except LLMError as primary_exc:
        METRICS.inc("llm.requests.error")
        if not cfg.llm_fallback_provider or not cfg.llm_fallback_model:
            log_event(
                logger,
                "llm.complete.failed",
                provider=primary_provider,
                model=primary_model,
                error=type(primary_exc).__name__,
            )
            raise

        fb_provider = cfg.llm_fallback_provider
        fb_model = cfg.llm_fallback_model
        fb_reason = f"primary:{primary_provider}:{type(primary_exc).__name__}"
        text, usage = _post_with_retries(
            provider=fb_provider,
            model=fb_model,
            prompt=prompt,
            system=system,
            temperature=temperature,
            timeout_seconds=cfg.llm_timeout_seconds,
            max_retries=cfg.llm_max_retries,
            max_response_bytes=cfg.llm_max_response_bytes,
            response_format=response_format,
            transport=transport,
        )
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        METRICS.inc("llm.requests.fallback")
        METRICS.observe_ms("llm.latency_ms", latency_ms)
        log_event(
            logger,
            "llm.complete.fallback",
            provider=fb_provider,
            model=fb_model,
            fallback_reason=fb_reason,
            latency_ms=latency_ms,
        )
        return LLMResponse(
            text=text,
            provider=fb_provider,
            model=fb_model,
            prompt_version=prompt_version,
            schema_version=schema_version,
            latency_ms=latency_ms,
            usage=usage,
            fallback_used=True,
            fallback_reason=fb_reason,
        )


def complete(
    prompt: str,
    system: str = "",
    model: str = DEFAULT_MODEL,
    temperature: float = 0.0,
) -> str:
    return complete_response(
        prompt=prompt, system=system, model=model, temperature=temperature
    ).text


def list_models(*, max_bytes: int | None = None, client: httpx.Client | None = None) -> list[str]:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise LLMError("GROQ_API_KEY is missing. Add it to your .env file.")

    cfg = get_settings()
    limit = max_bytes if max_bytes is not None else cfg.llm_max_response_bytes
    if limit <= 0 or limit > cfg.llm_max_response_bytes:
        raise LLMError(f"max_bytes must be within 1..{cfg.llm_max_response_bytes}")

    try:
        raw, _, _ = fetch_allowlisted_bytes(
            GROQ_MODELS_URL,
            allowed_hosts=GROQ_ALLOWED_HOSTS,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout_seconds=cfg.llm_timeout_seconds,
            max_bytes=limit,
            max_redirects=0,
            client=client,
            check_dns=(client is None),
        )
    except httpx.HTTPStatusError as exc:
        raise LLMError(f"Groq returned {exc.response.status_code}") from exc
    except (UnsafeURLError, ValueError, OSError) as exc:
        raise LLMError(f"Groq model listing failed: {exc}") from exc

    data = json.loads(raw.decode("utf-8"))
    return sorted(item["id"] for item in data["data"])
