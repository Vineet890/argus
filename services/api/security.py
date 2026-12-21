"""Pure ASGI FastAPI security middleware: body limits, rate limits, headers, metrics."""

from __future__ import annotations

import threading
import time
from collections import deque
from uuid import uuid4

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from packages.core.metrics import METRICS


class BodySizeLimitMiddleware:
    """Pure ASGI body size limiter that rejects oversized payloads without buffering unbounded bytes."""

    def __init__(self, app: ASGIApp, max_bytes: int = 65536) -> None:
        self.app = app
        self._max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.lower(): v for k, v in scope.get("headers", ())}
        declared = headers.get(b"content-length")
        if declared is not None:
            try:
                if int(declared) > self._max_bytes:
                    response = JSONResponse(
                        status_code=413,
                        content={"detail": "Request payload exceeds size limit"},
                    )
                    await response(scope, receive, send)
                    return
            except ValueError:
                response = JSONResponse(
                    status_code=400,
                    content={"detail": "Invalid Content-Length header"},
                )
                await response(scope, receive, send)
                return

        method = scope.get("method", "GET").upper()
        if method in {"GET", "HEAD", "OPTIONS", "DELETE"}:
            await self.app(scope, receive, send)
            return

        chunks: list[bytes] = []
        total = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            total += len(chunk)
            if total > self._max_bytes:
                response = JSONResponse(
                    status_code=413,
                    content={"detail": "Request payload exceeds size limit"},
                )
                await response(scope, receive, send)
                return
            chunks.append(chunk)
            if not message.get("more_body", False):
                break

        full_body = b"".join(chunks)
        delivered = False

        async def replay_receive() -> Message:
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": full_body, "more_body": False}
            return await receive()

        await self.app(scope, replay_receive, send)


class RateLimitMiddleware:
    """Bounded sliding-window per-IP/path rate limiter with stricter /auth/login cap."""

    def __init__(
        self,
        app: ASGIApp,
        max_per_minute: int = 60,
        login_max_per_minute: int = 10,
        max_buckets: int = 2048,
    ) -> None:
        self.app = app
        self._max = max_per_minute
        self._login_max = login_max_per_minute
        self._max_buckets = max_buckets
        self._buckets: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = (scope.get("path") or "")[:64]
        if scope["type"] != "http" or path == "/health":
            await self.app(scope, receive, send)
            return

        client = scope.get("client")
        client_ip = client[0] if client else "unknown"
        is_login = path.endswith("/auth/login")
        limit = self._login_max if is_login else self._max
        key = f"{client_ip}:{'login' if is_login else path}"
        now = time.monotonic()

        with self._lock:
            if key not in self._buckets and len(self._buckets) >= self._max_buckets:
                stale = [
                    k for k, q in self._buckets.items() if not q or now - q[-1] >= 60.0
                ]
                for k in stale:
                    del self._buckets[k]
                if len(self._buckets) >= self._max_buckets:
                    oldest_key = next(iter(self._buckets))
                    del self._buckets[oldest_key]
            bucket = self._buckets.setdefault(key, deque())
            while bucket and now - bucket[0] >= 60.0:
                bucket.popleft()
            if len(bucket) >= limit:
                exceeded = True
            else:
                exceeded = False
                bucket.append(now)

        if exceeded:
            METRICS.inc("http.rate_limited")
            response = JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded; retry shortly"},
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


class SecurityHeadersMiddleware:
    """Attach security headers, correlation ID, and lightweight latency metrics."""

    def __init__(self, app: ASGIApp, *, enable_hsts: bool = False) -> None:
        self.app = app
        self._enable_hsts = enable_hsts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = time.perf_counter()
        headers = {k.lower(): v for k, v in scope.get("headers", ())}
        raw_cid = headers.get(b"x-correlation-id", b"").decode("latin-1").strip()
        correlation_id = raw_cid[:128] if raw_cid else str(uuid4())
        scope.setdefault("state", {})["correlation_id"] = correlation_id
        status_code = 0

        async def send_with_headers(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 0))
                resp_headers = list(message.get("headers", []))
                extra = [
                    (b"x-correlation-id", correlation_id.encode("latin-1")),
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"cache-control", b"no-store"),
                    (
                        b"permissions-policy",
                        b"geolocation=(), microphone=(), camera=(), payment=()",
                    ),
                    (
                        b"content-security-policy",
                        b"default-src 'none'; frame-ancestors 'none'",
                    ),
                ]
                if self._enable_hsts:
                    extra.append(
                        (
                            b"strict-transport-security",
                            b"max-age=31536000; includeSubDomains",
                        )
                    )
                existing_keys = {k.lower() for k, _ in resp_headers}
                for key, value in extra:
                    if key not in existing_keys:
                        resp_headers.append((key, value))
                message = {**message, "headers": resp_headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)
        elapsed_ms = (time.perf_counter() - started) * 1000
        METRICS.inc("http.requests.total")
        if status_code >= 500:
            METRICS.inc("http.requests.5xx")
        elif status_code >= 400:
            METRICS.inc("http.requests.4xx")
        METRICS.observe_ms("http.latency_ms", elapsed_ms)
