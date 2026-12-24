"""Resilient LLM provider gateway with bounded retry, circuit breaker, and fallback.

This module is the ONLY layer allowed to communicate with external LLM providers.
It enforces timeouts, response-size limits, prompt limits, rate limits, safe
logging, and explicit fallback labels (never silent model switches).
"""

from __future__ import annotations

import json
import os
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx
from dotenv import load_dotenv

from packages.core.config import CASSETTE_PATH, get_settings
from packages.core.logging_utils import get_logger, log_event, sanitize_log_text
from packages.core.metrics import METRICS
from packages.core import tracing
from packages.core.net_security import (
    UnsafeURLError,
    fetch_allowlisted_bytes,
    post_allowlisted_json,
    validate_outbound_url,
)

load_dotenv()

logger = get_logger("veridict.llm")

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


class _ProviderSkipped(LLMError):
    """Internal: provider lacks required configuration; skip without failing."""

    def __init__(self, provider: str, reason: str) -> None:
        super().__init__(f"Provider {provider!r} skipped: {reason}")
        self.provider = provider
        self.reason = reason


class _ProviderAttemptError(LLMError):
    """Internal: a single provider attempt failed; carries a safe trigger tag."""

    def __init__(self, provider: str, trigger: str, message: str) -> None:
        super().__init__(message)
        self.provider = provider
        self.trigger = trigger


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
    chain_path: tuple[str, ...] = ()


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


# --- Provider-chain audit hooks -------------------------------------------
# The gateway itself has no AuditLog handle; services register a hook that
# appends entries to the tamper-evident hash chain. Entries never contain
# API keys, credentialed URLs, or headers — provider/model/trigger only.

_AUDIT_HOOKS: list[Callable[[dict[str, Any]], None]] = []


def register_llm_audit_hook(fn: Callable[[dict[str, Any]], None]) -> None:
    with _STATE_LOCK:
        if fn not in _AUDIT_HOOKS:
            _AUDIT_HOOKS.append(fn)


_AUDIT_SINK_ERRORS: tuple[type[BaseException], ...] = (
    ValueError,
    TypeError,
    KeyError,
    RuntimeError,
    OSError,
)


def _emit_audit(entry: dict[str, Any]) -> None:
    with _STATE_LOCK:
        hooks = list(_AUDIT_HOOKS)
    for fn in hooks:
        try:
            fn(entry)
        except _AUDIT_SINK_ERRORS:
            # Audit sinks must never break the LLM path.
            pass


OPENROUTER_ALLOWED_HOSTS = frozenset({"openrouter.ai"})


def _openai_compat_config(
    provider: str,
    *,
    url_env: str,
    key_env: str,
    hosts_env: str,
    default_hosts: frozenset[str],
) -> tuple[str, str, frozenset[str]]:
    url = (os.getenv(url_env) or "").strip()
    api_key = os.getenv(key_env)
    hosts_raw = os.getenv(hosts_env)
    allowed_hosts = (
        frozenset(h.strip().lower() for h in hosts_raw.split(",") if h.strip())
        if hosts_raw
        else default_hosts
    )
    if not api_key or not url or not allowed_hosts:
        raise _ProviderSkipped(
            provider,
            f"requires {key_env}, {url_env}, and {hosts_env} (or a safe default host)",
        )
    try:
        validate_outbound_url(url, allowed_hosts, check_dns=False)
    except UnsafeURLError as exc:
        raise _ProviderAttemptError(
            provider, "policy_blocked", f"{provider} URL rejected: {exc}"
        ) from exc
    return url, api_key, allowed_hosts


def _provider_config(provider: str) -> tuple[str, str, frozenset[str]]:
    if provider == "groq":
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise _ProviderSkipped(provider, "GROQ_API_KEY is not set")
        return GROQ_URL, api_key, GROQ_ALLOWED_HOSTS
    if provider == "openrouter":
        return _openai_compat_config(
            provider,
            url_env="LLM_PROVIDER_OPENROUTER_URL",
            key_env="LLM_PROVIDER_OPENROUTER_API_KEY",
            hosts_env="LLM_PROVIDER_OPENROUTER_ALLOWED_HOSTS",
            default_hosts=OPENROUTER_ALLOWED_HOSTS,
        )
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
            raise _ProviderSkipped(
                provider,
                "fallback provider requires LLM_FALLBACK_API_KEY, "
                "LLM_FALLBACK_URL, and LLM_FALLBACK_ALLOWED_HOSTS",
            )
        try:
            validate_outbound_url(url, allowed_hosts, check_dns=False)
        except UnsafeURLError as exc:
            raise _ProviderAttemptError(
                provider, "policy_blocked", f"Fallback provider URL rejected: {exc}"
            ) from exc
        return url, api_key, allowed_hosts
    raise LLMError(f"Unsupported LLM provider: {provider}")


def _provider_model(provider: str, cfg: Any, explicit_model: str | None) -> str:
    if provider == "openrouter":
        return (
            os.getenv("LLM_PROVIDER_OPENROUTER_MODEL", "").strip()
            or explicit_model
            or cfg.llm_primary_model
        )
    return explicit_model or cfg.llm_primary_model


def _provider_limits(provider: str, cfg: Any) -> tuple[float, int]:
    overrides = cfg.llm_provider_overrides.get(provider, {})
    return (
        float(overrides.get("timeout_seconds", cfg.llm_timeout_seconds)),
        int(overrides.get("max_retries", cfg.llm_max_retries)),
    )


def _cassette_lookup(
    *,
    prompt: str,
    system: str,
    model: str,
    temperature: float,
    prompt_version: str,
) -> tuple[str, dict[str, Any]]:
    """Replay-only cassette lookup; raises _ProviderAttemptError on miss."""
    from packages.core import cassette as _cassette  # lazy: avoids import cycle

    if not CASSETTE_PATH.exists():
        raise _ProviderAttemptError("cassette", "cassette_miss", "cassette file missing")
    try:
        store = json.loads(CASSETTE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise _ProviderAttemptError(
            "cassette", "cassette_miss", f"cassette unreadable: {type(exc).__name__}"
        ) from exc
    key = _cassette.cassette_key_for(
        prompt=prompt,
        system=system,
        model=model,
        temperature=temperature,
        provider="groq",
        prompt_version=prompt_version,
    )
    if key in store:
        return str(store[key]), {}
    raise _ProviderAttemptError("cassette", "cassette_miss", "cassette miss")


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

    try:
        breaker.check()
    except CircuitOpenError as exc:
        raise _ProviderAttemptError(
            provider, "circuit_open", f"{provider} circuit breaker open"
        ) from exc
    try:
        limiter.acquire()
    except RateLimitError as exc:
        raise _ProviderAttemptError(
            provider, "rate_limited", f"{provider} local rate limit exhausted"
        ) from exc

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
            raise _ProviderAttemptError(
                provider, "policy_blocked", f"{provider} request blocked by outbound policy"
            ) from exc
        except ValueError as exc:
            breaker.record_failure()
            raise _ProviderAttemptError(
                provider, "response_invalid", f"{provider} response rejected"
            ) from exc
        except httpx.TimeoutException as exc:
            last_error = exc
            if attempt < max_retries:
                backoff = (0.25 * (2**attempt)) + secrets.randbelow(101) / 1000.0
                time.sleep(backoff)
                continue
            breaker.record_failure()
            raise _ProviderAttemptError(
                provider, "timeout",
                f"{provider} request timed out after {attempt + 1} attempts",
            ) from exc
        except (httpx.ConnectError, httpx.ReadError, OSError) as exc:
            last_error = exc
            if attempt < max_retries:
                backoff = (0.25 * (2**attempt)) + secrets.randbelow(101) / 1000.0
                time.sleep(backoff)
                continue
            breaker.record_failure()
            raise _ProviderAttemptError(
                provider, "transport",
                f"{provider} request failed after {attempt + 1} attempts: {type(exc).__name__}",
            ) from exc

        if status_code == 429:
            # Provider-side rate limit: advance the chain immediately, zero retries.
            breaker.record_failure()
            raise _ProviderAttemptError(
                provider, "http_429", f"{provider} returned 429 (rate limited)"
            )

        if status_code in {500, 502, 503, 504}:
            last_error = LLMError(
                f"{provider} returned transient status {status_code}"
            )
            if attempt < max_retries:
                backoff = (0.25 * (2**attempt)) + secrets.randbelow(101) / 1000.0
                time.sleep(backoff)
                continue
            breaker.record_failure()
            raise _ProviderAttemptError(
                provider, "http_transient",
                f"{provider} returned {status_code} after retries",
            )

        if status_code != 200:
            # Non-retryable client error (e.g., 400/401/403).
            breaker.record_failure()
            err_text = raw_bytes.decode("utf-8", errors="replace")
            raise _ProviderAttemptError(
                provider, "http_status",
                f"{provider} returned {status_code}: "
                f"{sanitize_log_text(err_text, max_length=160)}",
            )

        if len(raw_bytes) > max_response_bytes:
            breaker.record_failure()
            raise _ProviderAttemptError(
                provider, "response_too_large",
                f"{provider} response exceeded {max_response_bytes} byte limit",
            )

        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
            text = payload["choices"][0]["message"]["content"]
            if not isinstance(text, str):
                raise ValueError("choice message content is not a string")
            usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            breaker.record_failure()
            raise _ProviderAttemptError(
                provider, "schema_invalid",
                f"{provider} returned malformed response envelope",
            ) from exc

        breaker.record_success()
        return text, usage

    breaker.record_failure()
    raise _ProviderAttemptError(
        provider, "exhausted", f"{provider} exhausted retries: {last_error}"
    )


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
    """Walk the configured provider chain with deterministic failover.

    Providers are tried in the exact order given by ``llm_provider_chain``.
    A provider switch is NOT a fallback: ``fallback_used`` stays False and
    eval ``fallback_rate`` semantics are unchanged. If every provider fails
    (or the monotonic chain budget is exceeded) an LLMError is raised, which
    callers already treat as the deterministic abstain path.
    """
    cfg = get_settings()
    if len(prompt) + len(system) > cfg.llm_max_prompt_chars:
        raise LLMError(
            f"Prompt size exceeds gateway limit ({cfg.llm_max_prompt_chars} chars)"
        )

    chain = list(cfg.llm_provider_chain)
    deadline = time.monotonic() + cfg.llm_chain_budget_seconds
    started = time.perf_counter()
    attempted: list[str] = []
    last_exc: Exception | None = None
    idx = 0

    while idx < len(chain):
        provider = chain[idx]
        if time.monotonic() >= deadline:
            _emit_audit(
                {
                    "event_type": "llm.chain_budget_exceeded",
                    "budget_seconds": cfg.llm_chain_budget_seconds,
                    "attempted": list(attempted),
                }
            )
            METRICS.inc("llm.requests.error")
            raise LLMError("LLM provider chain budget exceeded")

        prov_model = _provider_model(provider, cfg, model)
        timeout_s, max_retries = _provider_limits(provider, cfg)
        attempt_started = time.perf_counter()

        try:
            if provider == "cassette":
                text, usage = _cassette_lookup(
                    prompt=prompt,
                    system=system,
                    model=prov_model,
                    temperature=temperature,
                    prompt_version=prompt_version,
                )
                cassette_hit = True
            else:
                text, usage = _post_with_retries(
                    provider=provider,
                    model=prov_model,
                    prompt=prompt,
                    system=system,
                    temperature=temperature,
                    timeout_seconds=timeout_s,
                    max_retries=max_retries,
                    max_response_bytes=cfg.llm_max_response_bytes,
                    response_format=response_format,
                    transport=transport,
                )
                cassette_hit = False
        except _ProviderSkipped as skip:
            _emit_audit(
                {
                    "event_type": "llm.provider_skipped",
                    "provider": provider,
                    "reason": skip.reason,
                }
            )
            METRICS.inc(f"llm.provider.{provider}.skipped")
            collector = tracing.current()
            if collector is not None:
                collector.gateway_event(
                    name="llm.provider_skipped",
                    fields={"provider": provider, "reason": skip.reason},
                )
            idx += 1
            continue
        except _ProviderAttemptError as exc:
            attempted.append(provider)
            last_exc = exc
            attempt_ms = round((time.perf_counter() - attempt_started) * 1000, 2)
            _emit_audit(
                {
                    "event_type": "llm.provider_attempt",
                    "provider": provider,
                    "model": prov_model,
                    "chain_index": idx,
                    "success": False,
                    "trigger": exc.trigger,
                    "latency_ms": attempt_ms,
                }
            )
            METRICS.inc(f"llm.provider.{provider}.error")
            collector = tracing.current()
            if collector is not None:
                collector.gateway_attempt(
                    provider=provider,
                    model=prov_model,
                    chain_index=idx,
                    success=False,
                    trigger=exc.trigger,
                    latency_ms=attempt_ms,
                )
            if idx + 1 < len(chain):
                _emit_audit(
                    {
                        "event_type": "llm.provider_switch",
                        "from_provider": provider,
                        "to_provider": chain[idx + 1],
                        "trigger": exc.trigger,
                        "chain_index": idx + 1,
                    }
                )
                METRICS.inc("llm.provider_switch.count")
                if collector is not None:
                    collector.gateway_event(
                        name="llm.provider_switch",
                        fields={
                            "from_provider": provider,
                            "to_provider": chain[idx + 1],
                            "trigger": exc.trigger,
                            "chain_index": idx + 1,
                        },
                    )
            idx += 1
            continue

        attempted.append(provider)
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        attempt_ms = round((time.perf_counter() - attempt_started) * 1000, 2)
        _emit_audit(
            {
                "event_type": "llm.provider_attempt",
                "provider": provider,
                "model": prov_model,
                "chain_index": idx,
                "success": True,
                "trigger": None,
                "latency_ms": attempt_ms,
                "cassette_hit": cassette_hit,
            }
        )
        METRICS.inc(f"llm.provider.{provider}.ok")
        METRICS.inc("llm.requests.ok")
        METRICS.observe_ms("llm.latency_ms", latency_ms)
        collector = tracing.current()
        if collector is not None:
            tokens_in = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
            tokens_out = int(
                usage.get("completion_tokens") or usage.get("output_tokens") or 0
            )
            collector.gateway_attempt(
                provider=provider,
                model=prov_model,
                chain_index=idx,
                success=True,
                trigger=None,
                latency_ms=attempt_ms,
                cassette_hit=cassette_hit,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
            )
        log_event(
            logger,
            "llm.complete.ok",
            provider=provider,
            model=prov_model,
            prompt_version=prompt_version,
            latency_ms=latency_ms,
            chain_path=">".join(attempted),
            fallback_used=False,
        )
        return LLMResponse(
            text=text,
            provider=provider,
            model=prov_model,
            prompt_version=prompt_version,
            schema_version=schema_version,
            latency_ms=latency_ms,
            usage=usage,
            fallback_used=False,
            cassette_hit=cassette_hit,
            chain_path=tuple(attempted),
        )

    METRICS.inc("llm.requests.error")
    _emit_audit(
        {
            "event_type": "llm.complete.failed",
            "chain": list(chain),
            "attempted": list(attempted),
            "error": type(last_exc).__name__ if last_exc else "no_attempts",
        }
    )
    log_event(
        logger,
        "llm.complete.failed",
        chain=">".join(chain),
        attempted=">".join(attempted),
        error=type(last_exc).__name__ if last_exc else "no_attempts",
    )
    if isinstance(last_exc, LLMError):
        raise last_exc
    raise LLMError("All configured LLM providers failed")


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
