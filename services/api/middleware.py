"""Per-actor token-bucket rate limiting middleware.

Identifies the caller by ``actor.id`` resolved from the session token
(``Authorization: Bearer`` or the ``veridict_session`` cookie) via the
app's ``AuthService``. Unauthenticated requests fall back to a per-IP
bucket. Session lookups are cached briefly so the limiter adds at most
one store read per token per TTL window.
"""

from __future__ import annotations

import hashlib
import threading
import time

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from packages.core.metrics import METRICS

SESSION_COOKIE = "veridict_session"


class _Bucket:
    __slots__ = ("tokens", "updated")

    def __init__(self, tokens: float, updated: float) -> None:
        self.tokens = tokens
        self.updated = updated


class ActorRateLimitMiddleware:
    """Token-bucket limiter: ``rpm`` requests per ``window_seconds`` per actor."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        rpm: int = 100,
        window_seconds: float = 60.0,
        max_buckets: int = 4096,
        actor_cache_ttl: float = 60.0,
    ) -> None:
        self.app = app
        self._capacity = float(rpm)
        self._refill_per_sec = rpm / window_seconds
        self._window = window_seconds
        self._max_buckets = max_buckets
        self._cache_ttl = actor_cache_ttl
        self._buckets: dict[str, _Bucket] = {}
        self._actor_cache: dict[str, tuple[str | None, float]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _extract_token(scope: Scope) -> str | None:
        headers = {k.lower(): v for k, v in scope.get("headers", ())}
        auth = headers.get(b"authorization", b"").decode("latin-1")
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
            if token:
                return token
        for k, v in scope.get("headers", ()):
            if k.lower() == b"cookie":
                for part in v.decode("latin-1").split(";"):
                    name, _, val = part.strip().partition("=")
                    if name == SESSION_COOKIE and val:
                        return val
        return None

    def _actor_id(self, scope: Scope, token: str) -> str | None:
        app = scope.get("app")
        auth = getattr(getattr(app, "state", None), "auth_service", None)
        if auth is None:
            return None
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        now = time.monotonic()
        with self._lock:
            cached = self._actor_cache.get(token_hash)
            if cached is not None and cached[1] > now:
                return cached[0]
        try:
            session = auth.resolve_session(token)
        except Exception:  # noqa: BLE001 - limiter must fail open, never break requests
            session = None
        actor_id = session.actor.actor_id if session is not None else None
        with self._lock:
            if len(self._actor_cache) >= self._max_buckets:
                stale = [k for k, (_, exp) in self._actor_cache.items() if exp <= now]
                for k in stale:
                    del self._actor_cache[k]
                if len(self._actor_cache) >= self._max_buckets:
                    self._actor_cache.pop(next(iter(self._actor_cache)))
            self._actor_cache[token_hash] = (actor_id, now + self._cache_ttl)
        return actor_id

    def _client_ip(self, scope: Scope) -> str:
        client = scope.get("client")
        return client[0] if client else "unknown"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = (scope.get("path") or "")[:64]
        if scope["type"] != "http" or path in ("/health", "/metrics"):
            await self.app(scope, receive, send)
            return

        token = self._extract_token(scope)
        if token is not None:
            actor_id = self._actor_id(scope, token)
            key = f"actor:{actor_id}" if actor_id else f"token:{hashlib.sha256(token.encode()).hexdigest()[:16]}"
        else:
            key = f"ip:{self._client_ip(scope)}"

        now = time.monotonic()
        retry_after = 0.0
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                if len(self._buckets) >= self._max_buckets:
                    stale = [
                        k for k, b in self._buckets.items()
                        if now - b.updated >= self._window
                    ]
                    for k in stale:
                        del self._buckets[k]
                    if len(self._buckets) >= self._max_buckets:
                        oldest = min(self._buckets, key=lambda k: self._buckets[k].updated)
                        del self._buckets[oldest]
                bucket = _Bucket(self._capacity, now)
                self._buckets[key] = bucket
            else:
                elapsed = now - bucket.updated
                bucket.tokens = min(
                    self._capacity, bucket.tokens + elapsed * self._refill_per_sec
                )
                bucket.updated = now
            if bucket.tokens >= 1.0:
                bucket.tokens -= 1.0
                allowed = True
            else:
                allowed = False
                retry_after = (1.0 - bucket.tokens) / self._refill_per_sec

        if not allowed:
            METRICS.inc("http.rate_limited")
            response = JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded; retry shortly"},
                headers={"Retry-After": str(max(1, int(retry_after + 0.999)))},
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
            self._actor_cache.clear()


class PrometheusMetricsMiddleware:
    """RED metrics: request count, latency histogram, DB pool gauge."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    @staticmethod
    def _handler(scope: Scope) -> str:
        route = scope.get("route")
        path = getattr(route, "path", None) or scope.get("path", "")
        return str(path)[:128]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        from packages.core import prom_metrics

        if not prom_metrics.metrics_enabled():
            await self.app(scope, receive, send)
            return

        started = time.perf_counter()
        status = 0

        async def send_wrapper(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = int(message.get("status", 0))
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            duration = time.perf_counter() - started
            prom_metrics.observe_request(
                scope.get("method", "GET"),
                self._handler(scope),
                status or 0,
                duration,
            )
            try:
                from packages.db.connection import get_pool

                prom_metrics.observe_db_pool(get_pool().active_count())
            except Exception:  # noqa: BLE001
                pass
