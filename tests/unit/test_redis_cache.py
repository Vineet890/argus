"""Unit tests for the Redis cache client — fail-open semantics."""

from __future__ import annotations

import time

import pytest

from packages.db.redis_cache import RedisCacheClient


class FakeRedis:
    """Minimal in-memory stand-in for the redis-py sync client."""

    def __init__(self) -> None:
        self.kv: dict[str, tuple[str, float | None]] = {}
        self.sets: dict[str, set[str]] = {}
        self.zsets: dict[str, dict[str, float]] = {}

    def _live(self, key: str) -> bool:
        if key not in self.kv:
            return False
        _, exp = self.kv[key]
        if exp is not None and time.time() > exp:
            del self.kv[key]
            return False
        return True

    def ping(self) -> bool:
        return True

    def get(self, key: str):
        return self.kv[key][0] if self._live(key) else None

    def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self.kv[key] = (value, time.time() + ex if ex else None)
        return True

    def delete(self, *keys: str) -> int:
        n = 0
        for k in keys:
            n += int(self.kv.pop(k, None) is not None)
            self.sets.pop(k, None)
            self.zsets.pop(k, None)
        return n

    def exists(self, key: str) -> int:
        return int(self._live(key))

    def sadd(self, key: str, *members: str) -> int:
        s = self.sets.setdefault(key, set())
        before = len(s)
        s.update(members)
        return len(s) - before

    def expire(self, key: str, seconds: int) -> bool:
        if key in self.sets or key in self.zsets:
            return True
        return self._live(key)

    def smembers(self, key: str) -> set[str]:
        return set(self.sets.get(key, set()))

    def zadd(self, key: str, mapping: dict[str, float]) -> int:
        z = self.zsets.setdefault(key, {})
        before = len(z)
        z.update(mapping)
        return len(z) - before

    def zrange(self, key: str, start: int, stop: int) -> list[str]:
        items = sorted(self.zsets.get(key, {}).items(), key=lambda kv: kv[1])
        if stop < 0:
            stop = len(items) + stop
        return [k for k, _ in items[start:stop + 1]]

    def zremrangebysrank(self, key: str, start: int, stop: int) -> int:
        items = sorted(self.zsets.get(key, {}).items(), key=lambda kv: kv[1])
        if stop < 0:
            stop = len(items) + stop
        drop = {k for k, _ in items[start:stop + 1]}
        z = self.zsets.get(key, {})
        for k in drop:
            z.pop(k, None)
        return len(drop)


def _client_with_fake() -> tuple[RedisCacheClient, FakeRedis]:
    client = RedisCacheClient(enabled=True, url="redis://unused")
    fake = FakeRedis()
    client._client = fake
    return client, fake


def test_get_set_roundtrip_and_hit() -> None:
    client, _ = _client_with_fake()
    assert client.get("k") is None
    assert client.set("k", "v", ttl=30) is True
    assert client.get("k") == "v"
    assert client.exists("k") is True


def test_ttl_expiry_respected() -> None:
    client, fake = _client_with_fake()
    client.set("k", "v", ttl=1)
    key = "k"
    fake.kv[key] = ("v", time.time() - 1)  # force expiry
    assert client.get(key) is None
    assert client.exists(key) is False


def test_delete_removes_key() -> None:
    client, _ = _client_with_fake()
    client.set("a", "1", ttl=30)
    client.set("b", "2", ttl=30)
    assert client.delete("a") == 1
    assert client.get("a") is None
    assert client.get("b") == "2"


def test_disabled_client_is_fail_open() -> None:
    client = RedisCacheClient(enabled=False, url="redis://unused")
    assert client.available() is False
    assert client.get("k") is None
    assert client.set("k", "v", ttl=1) is False
    assert client.delete("k") == 0
    assert client.smembers("s") == set()
    assert client.zrange("z", 0, -1) == []


def test_cache_key_namespacing() -> None:
    client, _ = _client_with_fake()
    assert client.cache_key("unread", "t1", "u1") == "vcache:unread:t1:u1"


def test_index_helpers_roundtrip() -> None:
    client, _ = _client_with_fake()
    client.sadd("idx", "k1", "k2")
    assert client.smembers("idx") == {"k1", "k2"}
    client.zadd("zidx", "k1", 1.0)
    client.zadd("zidx", "k2", 2.0)
    assert client.zrange("zidx", 0, -1) == ["k1", "k2"]
    client.zremrangebysrank("zidx", 0, 0)
    assert client.zrange("zidx", 0, -1) == ["k2"]


def test_unavailable_redis_fails_open(monkeypatch: pytest.MonkeyPatch) -> None:
    import redis as redis_lib

    def _boom(*a, **k):
        raise ConnectionError("no redis")

    monkeypatch.setattr(redis_lib.Redis, "from_url", staticmethod(_boom))
    client = RedisCacheClient(enabled=True, url="redis://unused")
    assert client.available() is False
    assert client.get("x") is None
    assert client.set("x", "y", ttl=5) is False
