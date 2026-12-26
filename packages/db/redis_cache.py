"""Redis cache client for hot read paths — fail-open by design.

Every operation degrades to a miss/no-op when Redis is disabled
(VERIDICT_REDIS_ENABLED=false) or unreachable, so the API keeps serving
from Postgres. Never let a cache failure reach a request path.
"""

from __future__ import annotations

import os
from typing import Any

_DEFAULT_URL = "redis://localhost:6379"


class RedisCacheClient:
    """Synchronous Redis client with lazy connection pooling.

    ``get`` returns the raw stored string or ``None`` on miss/error;
    ``set`` stores with TTL; index helpers (sadd/zadd/zrange/...) support
    tenant- and actor-scoped invalidation sets.
    """

    def __init__(
        self,
        url: str | None = None,
        enabled: bool | None = None,
        prefix: str = "vcache",
    ) -> None:
        if enabled is None:
            enabled = os.getenv("VERIDICT_REDIS_ENABLED", "true").lower() not in (
                "0", "false", "no", "off",
            )
        self.enabled = enabled
        self.url = url or os.getenv("VERIDICT_REDIS_URL", _DEFAULT_URL)
        self.prefix = prefix
        self._client: Any = None
        self._unavailable = False

    # -- connection -----------------------------------------------------

    def _conn(self) -> Any:
        if not self.enabled or self._unavailable:
            return None
        if self._client is None:
            try:
                import redis

                self._client = redis.Redis.from_url(
                    self.url,
                    decode_responses=True,
                    socket_connect_timeout=1,
                    socket_timeout=1,
                )
                self._client.ping()
            except Exception:  # noqa: BLE001 -- fail-open boundary
                self._unavailable = True
                self._client = None
        return self._client

    def available(self) -> bool:
        return self._conn() is not None

    # -- keys ------------------------------------------------------------

    def cache_key(self, *parts: object) -> str:
        return ":".join([self.prefix, *(str(p) for p in parts)])

    # -- primitives ------------------------------------------------------

    def get(self, key: str) -> str | None:
        try:
            c = self._conn()
            if c is None:
                return None
            value = c.get(key)
            try:
                from packages.core import prom_metrics

                prom_metrics.observe_cache("get", hit=value is not None)
            except Exception:  # noqa: BLE001
                pass
            return value
        except Exception:  # noqa: BLE001
            return None

    def set(self, key: str, value: str, ttl: int) -> bool:
        try:
            c = self._conn()
            if c is None:
                return False
            c.set(key, value, ex=max(1, int(ttl)))
            return True
        except Exception:  # noqa: BLE001
            return False

    def delete(self, *keys: str) -> int:
        try:
            c = self._conn()
            if c is None or not keys:
                return 0
            return int(c.delete(*keys))
        except Exception:  # noqa: BLE001
            return 0

    def exists(self, key: str) -> bool:
        try:
            c = self._conn()
            return bool(c.exists(key)) if c is not None else False
        except Exception:  # noqa: BLE001
            return False

    # -- index helpers (invalidation sets) --------------------------------

    def sadd(self, key: str, *members: str) -> None:
        try:
            c = self._conn()
            if c is not None and members:
                c.sadd(key, *members)
                c.expire(key, 120)
        except Exception:  # noqa: BLE001
            pass

    def smembers(self, key: str) -> set[str]:
        try:
            c = self._conn()
            return set(c.smembers(key)) if c is not None else set()
        except Exception:  # noqa: BLE001
            return set()

    def zadd(self, key: str, member: str, score: float) -> None:
        try:
            c = self._conn()
            if c is not None:
                c.zadd(key, {member: score})
                c.expire(key, 120)
        except Exception:  # noqa: BLE001
            pass

    def zrange(self, key: str, start: int, stop: int) -> list[str]:
        try:
            c = self._conn()
            return list(c.zrange(key, start, stop)) if c is not None else []
        except Exception:  # noqa: BLE001
            return []

    def zremrangebysrank(self, key: str, start: int, stop: int) -> None:
        try:
            c = self._conn()
            if c is not None:
                c.zremrangebysrank(key, start, stop)
        except Exception:  # noqa: BLE001
            pass


# Module-level default client used by packages.db.notifications.
cache = RedisCacheClient()


def touch() -> None:  # pragma: no cover - kept for future warm-up hooks
    """Eagerly establish the connection (used by startup checks)."""
    cache._conn()
