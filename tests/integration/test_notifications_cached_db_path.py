"""DB-path + real-Redis test for the notification cache layer.

Proves the shipped path: unread_count serves repeated calls from Redis
(only the first reaches Postgres) and an emit invalidates the tenant so
the next read hits the DB again. Skips when Redis is unavailable — the
cache is fail-open by design.
"""

from __future__ import annotations

import contextlib
import uuid

import pytest

from packages.core.contracts import Actor, Role
from packages.db import notifications as notif

pytestmark = pytest.mark.integration

TENANT = f"rc-{uuid.uuid4().hex[:8]}"


def _actor(role=Role.VIEWER, actor_id="u1", tenant=TENANT) -> Actor:
    return Actor(actor_id=actor_id, username="u", role=role,
                 tenant_id=tenant, actor_type="user")


@pytest.fixture()
def counting_connections(monkeypatch: pytest.MonkeyPatch):
    calls = {"n": 0}
    real = notif.pooled_connection

    @contextlib.contextmanager
    def counting():
        calls["n"] += 1
        with real() as conn:
            yield conn

    monkeypatch.setattr(notif, "pooled_connection", counting)
    return calls


def test_unread_count_cached_then_invalidated_on_emit(
    counting_connections, monkeypatch: pytest.MonkeyPatch,
) -> None:
    if not notif.cache.available():
        pytest.skip("Redis unavailable — cache is fail-open")
    actor = _actor()
    # warm unique keys for this run
    notif.cache.delete(notif._unread_key(actor))

    for _ in range(10):
        assert notif.unread_count(actor) == 0
    assert counting_connections["n"] == 1  # 9 hits served from Redis

    # Emit a tenant-visible event -> invalidates the actor's unread key.
    notif.emit_notification(
        tenant_id=TENANT, actor_id=None, event_type="filing",
        severity="info", title="cache invalidation probe",
        data={"issuer": "TEST"},
        dedupe_key=f"rc-test-{uuid.uuid4().hex}",
    )
    before = counting_connections["n"]
    assert notif.unread_count(actor) == 1  # fresh DB read post-invalidation
    assert counting_connections["n"] == before + 1

    # And the new value is cached again.
    assert notif.unread_count(actor) == 1
    assert counting_connections["n"] == before + 1


def test_events_list_cached_per_cursor(
    counting_connections,
) -> None:
    if not notif.cache.available():
        pytest.skip("Redis unavailable — cache is fail-open")
    actor = _actor(actor_id="u2")
    notif.cache.delete(notif._events_key(actor, None, 100))

    first = notif.list_notifications(actor, limit=100)
    assert isinstance(first, list)
    n_after_first = counting_connections["n"]
    second = notif.list_notifications(actor, limit=100)
    assert second == first
    assert counting_connections["n"] == n_after_first  # cache hit, no DB
