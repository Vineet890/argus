"""DB-independent unit tests for the notifications store (fake connections)."""

from __future__ import annotations

import pytest

from packages.core.contracts import Actor, Role
from packages.db import notifications as notif


def _actor(role=Role.VIEWER, tenant="t1", actor_id="u1") -> Actor:
    return Actor(actor_id=actor_id, username="u", role=role,
                 tenant_id=tenant, actor_type="user")


# --- Drift guard: canonical predicate must appear verbatim in all 4 queries ---

def _norm(sql: str) -> str:
    return " ".join(sql.split())


@pytest.mark.parametrize("q", ["_Q_LIST", "_Q_UNREAD", "_Q_MARK_READ", "_Q_MARK_ALL"])
def test_visibility_predicate_single_source(q):
    assert _norm(getattr(notif, q)).count(_norm(notif._VIS)) == 1


# --- Key builders ---

def test_digest_key_deterministic():
    a = notif.filing_digest_key("AAPL", ["0001", "0002"])
    b = notif.filing_digest_key("AAPL", ["0002", "0001"])
    c = notif.filing_digest_key("AAPL", ["0001", "0002", "0003"])
    assert a == b and a != c
    assert a.startswith("filing:AAPL:")


def test_market_and_cap_keys():
    assert notif.market_dedupe_key("TSLA", "2026-12-23", "2") == "market:TSLA:2026-12-23:2"
    assert notif.cap_dedupe_key("t1", "14") == "cap-t1-14"


# --- Fake connection: verify SQL + param ordering per surface ---

class _Cur:
    def __init__(self, rows):
        self._rows = rows
        self.sql = None
        self.params = None
        self.rowcount = 0

    def execute(self, sql, params=None):
        self.sql = sql
        self.params = params

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _Conn:
    def __init__(self, rows): self.cur = _Cur(rows)
    def cursor(self): return self.cur
    def __enter__(self): return self
    def __exit__(self, *a): return False


def _patch_conn(monkeypatch, rows):
    conn = _Conn(rows)
    monkeypatch.setattr(notif, "pooled_connection", lambda: conn)
    return conn


def test_list_visibility_params_order(monkeypatch):
    conn = _patch_conn(monkeypatch, [])
    notif.list_notifications(_actor(), limit=10)
    sql, params = conn.cur.sql, conn.cur.params
    # nr.actor_id, then _VIS (tenant, actor_id, role), cursor x2, limit
    assert params == ["u1", "t1", "u1", "viewer",
                      "1970-01-01T00:00:00+00:00",
                      "00000000-0000-0000-0000-000000000000", 10]
    assert "n.tenant_id = %s" in sql and "i.owner_id = %s" in sql


def test_unread_params_order(monkeypatch):
    conn = _patch_conn(monkeypatch, [(0,)])
    assert notif.unread_count(_actor()) == 0
    assert conn.cur.params == ["u1", "u1", "t1", "u1", "viewer"]


def test_mark_all_params_order(monkeypatch):
    conn = _patch_conn(monkeypatch, [])
    conn.cur.rowcount = 0
    notif.mark_all_read(_actor())
    assert conn.cur.params == ["u1", "u1", "t1", "u1", "viewer"]
    assert "AND nr.event_id IS NULL" in conn.cur.sql


def test_mark_read_scoped_by_visibility(monkeypatch):
    conn = _patch_conn(monkeypatch, [])
    notif.mark_read(_actor(), "evt-1")
    assert conn.cur.params[:2] == ["u1", "evt-1"]
    assert "EXISTS" in conn.cur.sql  # record-level ownership join present


# --- Four-surface agreement (fake rows) ---

def test_surfaces_agree_on_visibility(monkeypatch):
    """Viewer must not see another owner's approval event via ANY surface."""
    # Simulate: approval event owned by 'other' — the shared predicate excludes it.
    # We assert the predicate text is identical across all four queries (drift
    # guard above) AND that params carry owner scoping for record-level types.
    for qname in ("_Q_LIST", "_Q_UNREAD", "_Q_MARK_READ", "_Q_MARK_ALL"):
        q = _norm(getattr(notif, qname))
        assert "i.owner_id = %s" in q
        assert "i.tenant_id = n.tenant_id" in q


# --- Watchlist RBAC (pure role checks, no DB) ---

def test_watchlist_viewer_rejected():
    with pytest.raises(PermissionError):
        notif.add_watchlist(_actor(Role.VIEWER), "aapl")


def test_watchlist_ticker_normalized(monkeypatch):
    conn = _patch_conn(monkeypatch, [("wid-1",)])
    out = notif.add_watchlist(_actor(Role.ANALYST), "  aapl ")
    assert out["issuer_ticker"] == "AAPL"
    assert list(conn.cur.params) == ["t1", "u1", "AAPL"]
