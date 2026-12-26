"""Prometheus metrics: HTTP RED metrics, DB pool gauge, Redis cache counters.

All instruments are module-level singletons registered on the default
registry. ``VERIDICT_METRICS_ENABLED=false`` disables collection and the
``/metrics`` endpoint (fail-open: imports never break the app).
"""

from __future__ import annotations

import os

try:
    from prometheus_client import (  # noqa: F401
        CONTENT_TYPE_LATEST,
        Counter,
        Gauge,
        Histogram,
        generate_latest,
    )

    _AVAILABLE = True
except Exception:  # noqa: BLE001 -- metrics are best-effort
    _AVAILABLE = False
    CONTENT_TYPE_LATEST = "text/plain; version=0.0.4"

    class _Noop:
        def labels(self, *a, **k):
            return self

        def inc(self, *a, **k):
            pass

        def observe(self, *a, **k):
            pass

        def set(self, *a, **k):
            pass

        def set_function(self, *a, **k):
            pass

        def time(self):
            import contextlib

            return contextlib.nullcontext()

    Counter = Gauge = Histogram = _Noop  # type: ignore[assignment]

    def generate_latest() -> bytes:  # type: ignore[misc]
        return b""


def metrics_enabled() -> bool:
    return _AVAILABLE and os.getenv(
        "VERIDICT_METRICS_ENABLED", "true"
    ).strip().lower() not in {"0", "false", "no", "off"}


HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "handler", "status"],
)
HTTP_REQUEST_DURATION = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency",
    ["method", "handler"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)
DB_POOL_ACTIVE = Gauge(
    "db_pool_active_connections",
    "Currently checked-out Postgres connections",
)
REDIS_CACHE_HITS = Counter(
    "redis_cache_hits_total", "Redis cache hits", ["surface"]
)
REDIS_CACHE_MISSES = Counter(
    "redis_cache_misses_total", "Redis cache misses", ["surface"]
)


def observe_request(method: str, handler: str, status: int,
                    duration_s: float) -> None:
    if not metrics_enabled():
        return
    HTTP_REQUESTS_TOTAL.labels(method, handler, str(status)).inc()
    HTTP_REQUEST_DURATION.labels(method, handler).observe(duration_s)


def observe_db_pool(active: int) -> None:
    if metrics_enabled():
        DB_POOL_ACTIVE.set(active)


def observe_cache(surface: str, hit: bool) -> None:
    if not metrics_enabled():
        return
    (REDIS_CACHE_HITS if hit else REDIS_CACHE_MISSES).labels(surface).inc()
