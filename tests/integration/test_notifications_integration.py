"""DB-backed integration tests for the notifications store (migration 0008)."""

from __future__ import annotations

import uuid

import pytest

from packages.core.contracts import Actor, Role
from packages.db import notifications as notif

pytestmark = pytest.mark.integration

TENANT = f"nt-{uuid.uuid4().hex[:8]}"


def _actor(role=Role.VIEWER, actor_id="u1", tenant=TENANT) -> Actor:
    return Actor(actor_id=actor_id, username="u", role=role,
                 tenant_id=tenant, actor_type="user")


def _emit(event_type="filing", dedupe=None, actor_id=None, data=None):
    return notif.emit_notification(
        tenant_id=TENANT, actor_id=actor_id, event_type=event_type,
        severity="info", title=f"{event_type} test", data=data or {},
        dedupe_key=dedupe or f"{event_type}:{uuid.uuid4().hex}",
    )


def test_emit_list_unread_mark_all_roundtrip():
    ev = _emit("filing", data={"issuer": "AAPL"})
    assert ev is not None
    viewer = _actor()
    items = notif.list_notifications(viewer)
    assert any(i["event_id"] == ev["event_id"] for i in items)
    assert notif.unread_count(viewer) >= 1
    notif.mark_all_read(viewer)
    assert all(i["read"] for i in notif.list_notifications(viewer)
               if i["event_id"] == ev["event_id"])


def test_dedupe_key_idempotent():
    key = f"dup:{uuid.uuid4().hex}"
    first = _emit("filing", dedupe=key)
    second = _emit("filing", dedupe=key)
    assert first is not None and second is None


def test_cross_tenant_invisible():
    _emit("filing")
    other = _actor(tenant=f"other-{uuid.uuid4().hex[:8]}")
    assert all(i["tenant_id"] != TENANT for i in notif.list_notifications(other))
    assert notif.unread_count(other) == 0


def test_record_level_visibility_owner_only():
    inv = f"inv-{uuid.uuid4().hex[:8]}"
    owner = _actor(Role.VIEWER, "owner1")
    stranger = _actor(Role.VIEWER, "stranger1")
    admin = _actor(Role.ADMIN, "admin1")
    # Seed a minimal investigation row so the ownership join resolves.
    from packages.db.connection import pooled_connection
    mev = f"mev-{uuid.uuid4().hex[:8]}"
    with pooled_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO market_events (event_id, source_id, idempotency_key,"
            " headline, asset_class, sentiment_score, source_type, event_time,"
            " raw_content_hash, normalized_content_hash)"
            " VALUES (%s,'test',%s,'h','equity',0,'manual',now(),'h','h')",
            (mev, f"idem-{mev}"))
        cur.execute(
            "INSERT INTO investigations (investigation_id, event_id,"
            " idempotency_key, owner_id, tenant_id, status, outcome,"
            " graph_version, policy_version)"
            " VALUES (%s,%s,%s,%s,%s,'OPEN','pending','g1','p1')",
            (inv, mev, f"inv-idem-{inv}", "owner1", TENANT))
        conn.commit()
    ev = _emit("approval", actor_id="owner1",
               data={"investigation_id": inv})
    assert ev is not None
    assert any(i["event_id"] == ev["event_id"] for i in notif.list_notifications(owner))
    assert all(i["event_id"] != ev["event_id"]
               for i in notif.list_notifications(stranger))
    assert any(i["event_id"] == ev["event_id"] for i in notif.list_notifications(admin))
    # mark-all must not create read rows for invisible events
    notif.mark_all_read(stranger)
    with pooled_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM notification_reads WHERE actor_id=%s AND event_id=%s",
            ("stranger1", ev["event_id"]))
        assert cur.fetchone()[0] == 0


def test_watchlist_crud_and_rbac():
    analyst = _actor(Role.ANALYST, "an1")
    viewer = _actor(Role.VIEWER, "v1")
    admin = _actor(Role.ADMIN, "ad1")
    with pytest.raises(PermissionError):
        notif.add_watchlist(viewer, "aapl")
    w = notif.add_watchlist(analyst, "aapl")
    assert w["issuer_ticker"] == "AAPL"
    ids = {i["id"] for i in notif.list_watchlist(viewer)}
    assert w["id"] in ids  # viewer read-only but can list tenant rows
    assert notif.remove_watchlist(viewer, w["id"]) is False
    # Admin may remove another actor's watch (any-in-tenant rights).
    assert notif.remove_watchlist(admin, w["id"]) is True
    w2 = notif.add_watchlist(admin, "msft")
    assert w2["issuer_ticker"] == "MSFT"
    assert notif.remove_watchlist(admin, w2["id"]) is True


def test_market_move_emit_and_cooldown(monkeypatch):
    """emit_market_move: |Δ|≥2% emits once; cooldown suppresses repeat."""
    import packages.db.notifications as n

    issuer = f"MV{uuid.uuid4().hex[:6]}"
    kw = dict(tenant_id=TENANT, issuer=issuer, change_pct=3.5,
              price=101.0, day="2026-01-01")
    ev1 = n.emit_market_move(**kw)
    assert ev1 is not None and ev1["event_type"] == "market_move"
    # cooldown: second emit within 30 min returns None
    assert n.emit_market_move(**{**kw, "change_pct": 4.0, "price": 102.0}) is None
    # dedupe key is deterministic per issuer+day+band
    assert n.market_dedupe_key(issuer, "2026-01-01", "2") == \
        f"market:{issuer}:2026-01-01:2"


def test_check_watched_market_moves_disabled_by_default(monkeypatch):
    """Stooq wiring is inert unless VERIDICT_MARKET_ADAPTER_ENABLED=true."""
    from packages.data import market_data

    monkeypatch.delenv("VERIDICT_MARKET_ADAPTER_ENABLED", raising=False)
    assert market_data.check_watched_market_moves() == 0
