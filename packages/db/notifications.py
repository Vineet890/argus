"""Notification persistence (migration 0008).

WORM event log + per-event reads + dismissal prefs + tenant watchlist.
One shared visibility predicate (_visible_clause) is used by list, stream,
unread-count and mark-all so the surfaces can never drift.
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any

from psycopg.types.json import Jsonb

from packages.core.contracts import Actor, Role
from packages.db.connection import pooled_connection
from packages.db.redis_cache import cache

UNREAD_TTL = 5
EVENTS_TTL = 60
EVENTS_INDEX_CAP = 1000

ISSUER_LEVEL = "('filing','market_move','chain_verify','job_recovery')"
RECORD_LEVEL = "('approval','replay')"
HOURLY_CAP = 100
MARKET_COOLDOWN_MIN = 30
_CURSOR_EPOCH = ("1970-01-01T00:00:00+00:00",
                 "00000000-0000-0000-0000-000000000000")

# Canonical visibility predicate text — the single source of truth.
# The four query constants below MUST each contain this predicate verbatim;
# tests/unit/test_notifications.py::test_visibility_predicate_single_source
# fails on any drift between them.
_VIS = """n.tenant_id = %s AND (
    n.event_type IN ('filing','market_move','chain_verify','job_recovery')
    OR (n.event_type IN ('approval','replay')
        AND EXISTS (
            SELECT 1 FROM investigations i
            WHERE i.investigation_id = n.data->>'investigation_id'
              AND i.tenant_id = n.tenant_id
              AND (i.owner_id = %s OR %s = 'admin')
        ))
)"""

# Literal queries (bandit B608: no string construction at execute time).
# Each embeds _VIS verbatim — drift-guarded by the unit test.
_Q_LIST = """
    SELECT n.event_id, n.tenant_id, n.actor_id, n.event_type, n.severity,
           n.title, n.body, n.data, n.audit_chain_seq, n.created_at,
           (nr.event_id IS NOT NULL) AS read
    FROM notification_events n
    LEFT JOIN notification_reads nr
        ON nr.event_id = n.event_id AND nr.actor_id = %s
    WHERE n.tenant_id = %s AND (
    n.event_type IN ('filing','market_move','chain_verify','job_recovery')
    OR (n.event_type IN ('approval','replay')
        AND EXISTS (
            SELECT 1 FROM investigations i
            WHERE i.investigation_id = n.data->>'investigation_id'
              AND i.tenant_id = n.tenant_id
              AND (i.owner_id = %s OR %s = 'admin')
        ))
)
      AND (n.created_at, n.event_id) > (%s::timestamptz, %s::uuid)
    ORDER BY n.created_at, n.event_id
    LIMIT %s
"""

_Q_UNREAD = """
    SELECT COUNT(*) FROM notification_events n
    LEFT JOIN notification_reads nr
        ON nr.event_id = n.event_id AND nr.actor_id = %s
    LEFT JOIN notification_prefs np
        ON np.actor_id = %s AND np.tenant_id = n.tenant_id
    WHERE n.tenant_id = %s AND (
    n.event_type IN ('filing','market_move','chain_verify','job_recovery')
    OR (n.event_type IN ('approval','replay')
        AND EXISTS (
            SELECT 1 FROM investigations i
            WHERE i.investigation_id = n.data->>'investigation_id'
              AND i.tenant_id = n.tenant_id
              AND (i.owner_id = %s OR %s = 'admin')
        ))
)
      AND nr.event_id IS NULL
      AND (np.dismissed_at IS NULL OR n.created_at > np.dismissed_at)
"""

_Q_MARK_READ = """
    INSERT INTO notification_reads (actor_id, event_id)
    SELECT %s, n.event_id FROM notification_events n
    WHERE n.event_id = %s AND n.tenant_id = %s AND (
    n.event_type IN ('filing','market_move','chain_verify','job_recovery')
    OR (n.event_type IN ('approval','replay')
        AND EXISTS (
            SELECT 1 FROM investigations i
            WHERE i.investigation_id = n.data->>'investigation_id'
              AND i.tenant_id = n.tenant_id
              AND (i.owner_id = %s OR %s = 'admin')
        ))
)
    ON CONFLICT DO NOTHING
"""

_Q_MARK_ALL = """
    INSERT INTO notification_reads (actor_id, event_id, read_at)
    SELECT %s, n.event_id, now() FROM notification_events n
    LEFT JOIN notification_reads nr
        ON nr.event_id = n.event_id AND nr.actor_id = %s
    WHERE (n.tenant_id = %s AND (
    n.event_type IN ('filing','market_move','chain_verify','job_recovery')
    OR (n.event_type IN ('approval','replay')
        AND EXISTS (
            SELECT 1 FROM investigations i
            WHERE i.investigation_id = n.data->>'investigation_id'
              AND i.tenant_id = n.tenant_id
              AND (i.owner_id = %s OR %s = 'admin')
        ))
)) AND nr.event_id IS NULL
    ON CONFLICT DO NOTHING
"""

def _visible_params(actor: Actor) -> list[Any]:
    return [actor.tenant_id, actor.actor_id, actor.role.value]


# -- cache keys / invalidation -------------------------------------------

def _unread_key(actor: Actor) -> str:
    return cache.cache_key(
        "unread", actor.tenant_id, actor.actor_id, actor.role.value)


def _events_key(actor: Actor, since: tuple[str, str] | None,
                limit: int) -> str:
    cur = f"{since[0]}|{since[1]}" if since else "-"
    return cache.cache_key(
        "events", actor.tenant_id, actor.actor_id, actor.role.value,
        cur, limit)


def _uidy_key(tenant_id: str) -> str:
    return cache.cache_key("uidy", tenant_id)


def _eidx_key(tenant_id: str) -> str:
    return cache.cache_key("eidx", tenant_id)


def _aeidx_key(actor: Actor) -> str:
    return cache.cache_key(
        "aeidx", actor.tenant_id, actor.actor_id, actor.role.value)


def _track_unread(tenant_id: str, key: str) -> None:
    ik = _uidy_key(tenant_id)
    cache.sadd(ik, key)


def _track_events(actor: Actor, tenant_id: str, key: str) -> None:
    now = time.time()
    te = _eidx_key(tenant_id)
    ae = _aeidx_key(actor)
    for idx in (te, ae):
        cache.zadd(idx, key, now)
        cache.zremrangebysrank(idx, 0, -(EVENTS_INDEX_CAP + 1))


def _invalidate_tenant(tenant_id: str) -> None:
    """Drop every cached notification surface for a tenant (on emit)."""
    uidy = _uidy_key(tenant_id)
    cache.delete(*cache.smembers(uidy))
    cache.delete(uidy)
    eidx = _eidx_key(tenant_id)
    cache.delete(*cache.zrange(eidx, 0, -1))
    cache.delete(eidx)


def _invalidate_actor(actor: Actor) -> None:
    """Drop one actor's cached unread count and event lists."""
    cache.delete(_unread_key(actor))
    ae = _aeidx_key(actor)
    cache.delete(*cache.zrange(ae, 0, -1))
    cache.delete(ae)


def _row(r: Any) -> dict[str, Any]:
    return {
        "event_id": str(r[0]), "tenant_id": r[1], "actor_id": r[2],
        "event_type": r[3], "severity": r[4], "title": r[5], "body": r[6],
        "data": r[7] if isinstance(r[7], dict) else {},
        "audit_chain_seq": r[8],
        "created_at": r[9].isoformat() if r[9] else None,
        "read": bool(r[10]) if len(r) > 10 else False,
    }

def emit_notification(
    *, tenant_id: str, actor_id: str | None, event_type: str, title: str,
    body: str | None = None, data: dict[str, Any] | None = None,
    severity: str = "info", audit_chain_seq: int | None = None,
    dedupe_key: str,
) -> dict[str, Any] | None:
    from packages.core.tracing import _sanitize_value

    clean = _sanitize_value(data or {})
    with pooled_connection() as conn:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO notification_events
                        (tenant_id, actor_id, event_type, severity, title,
                         body, data, audit_chain_seq, dedupe_key)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (tenant_id, dedupe_key) DO NOTHING
                    RETURNING event_id, tenant_id, actor_id, event_type,
                              severity, title, body, data, audit_chain_seq, created_at
                    """,
                    (tenant_id, actor_id, event_type, severity, title, body,
                     Jsonb(clean), audit_chain_seq, dedupe_key),
                )
                r = cur.fetchone()
    if r is not None:
        _invalidate_tenant(tenant_id)
    return _row(r) if r else None


def list_notifications(actor: Actor, *, since: tuple[str, str] | None = None,
                       limit: int = 100) -> list[dict[str, Any]]:
    limit = max(1, min(limit, 500))
    key = _events_key(actor, since, limit)
    hit = cache.get(key)
    if hit is not None:
        try:
            return json.loads(hit)
        except (TypeError, ValueError):
            pass
    params = _visible_params(actor)
    cursor = since if since else _CURSOR_EPOCH
    params += [cursor[0], cursor[1]]
    with pooled_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                _Q_LIST,
                [actor.actor_id] + params + [limit],
            )
            rows = [_row(r) for r in cur.fetchall()]
    cache.set(key, json.dumps(rows, default=str), EVENTS_TTL)
    _track_events(actor, actor.tenant_id, key)
    return rows


def unread_count(actor: Actor) -> int:
    key = _unread_key(actor)
    hit = cache.get(key)
    if hit is not None:
        try:
            return int(hit)
        except (TypeError, ValueError):
            pass
    params = _visible_params(actor)
    with pooled_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                _Q_UNREAD,
                [actor.actor_id, actor.actor_id] + params,
            )
            n = int(cur.fetchone()[0])
    cache.set(key, str(n), UNREAD_TTL)
    _track_unread(actor.tenant_id, key)
    return n


def mark_read(actor: Actor, event_id: str) -> None:
    params = _visible_params(actor)
    with pooled_connection() as conn:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    _Q_MARK_READ,
                    [actor.actor_id, event_id] + params,
                )
    _invalidate_actor(actor)


def mark_all_read(actor: Actor) -> int:
    params = _visible_params(actor)
    with pooled_connection() as conn:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    _Q_MARK_ALL,
                    [actor.actor_id, actor.actor_id] + params,
                )
                n = cur.rowcount
    _invalidate_actor(actor)
    return n


def dismiss(actor: Actor) -> None:
    with pooled_connection() as conn:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO notification_prefs (actor_id, tenant_id, dismissed_at)
                       VALUES (%s,%s,now())
                       ON CONFLICT (actor_id, tenant_id)
                       DO UPDATE SET dismissed_at = now()""",
                    (actor.actor_id, actor.tenant_id),
                )
    _invalidate_actor(actor)


def add_watchlist(actor: Actor, ticker: str) -> dict[str, Any]:
    if actor.role == Role.VIEWER:
        raise PermissionError("viewer role is read-only on watchlist")
    t = ticker.strip().upper()
    with pooled_connection() as conn:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO notification_watchlist (tenant_id, actor_id, issuer_ticker)
                       VALUES (%s,%s,%s) ON CONFLICT (tenant_id, issuer_ticker) DO NOTHING
                       RETURNING id""",
                    (actor.tenant_id, actor.actor_id, t),
                )
                r = cur.fetchone()
    return {"id": str(r[0]) if r else None, "issuer_ticker": t}


def remove_watchlist(actor: Actor, watch_id: str) -> bool:
    with pooled_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT actor_id FROM notification_watchlist WHERE id=%s AND tenant_id=%s",
                (watch_id, actor.tenant_id))
            row = cur.fetchone()
    if row is None:
        return False
    if actor.role != Role.ADMIN and row[0] != actor.actor_id:
        return False
    with pooled_connection() as conn:
        with conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM notification_watchlist WHERE id=%s", (watch_id,))
    return True


def list_watchlist(actor: Actor) -> list[dict[str, Any]]:
    with pooled_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, issuer_ticker, actor_id, added_at FROM notification_watchlist
                   WHERE tenant_id=%s
                     AND (%s='admin' OR %s='viewer' OR actor_id=%s)
                   ORDER BY issuer_ticker""",
                (actor.tenant_id, actor.role.value, actor.role.value, actor.actor_id))
            return [{"id": str(r[0]), "issuer_ticker": r[1], "added_by": r[2],
                     "added_at": r[3].isoformat() if r[3] else None} for r in cur.fetchall()]


def watched_issuers(tenant_id: str) -> set[str]:
    with pooled_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT issuer_ticker FROM notification_watchlist WHERE tenant_id=%s",
                        (tenant_id,))
            return {r[0] for r in cur.fetchall()}


def hourly_count(tenant_id: str) -> int:
    with pooled_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM notification_events WHERE tenant_id=%s "
                "AND created_at > now() - interval '1 hour'", (tenant_id,))
            return int(cur.fetchone()[0])


def last_market_event(tenant_id: str, issuer: str) -> Any:
    with pooled_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT created_at FROM notification_events
                   WHERE tenant_id=%s AND event_type='market_move'
                     AND data->>'issuer'=%s
                   ORDER BY created_at DESC LIMIT 1""",
                (tenant_id, issuer))
            return cur.fetchone()


def filing_digest_key(issuer: str, accessions: list[str]) -> str:
    h = hashlib.sha256(",".join(sorted(accessions)).encode()).hexdigest()[:16]
    return f"filing:{issuer}:{h}"


def market_dedupe_key(issuer: str, day: str, band: str) -> str:
    return f"market:{issuer}:{day}:{band}"


def cap_dedupe_key(tenant_id: str, hour: str) -> str:
    return f"cap-{tenant_id}-{hour}"


def maybe_emit_capped(store_emit, *, tenant_id: str, **kw) -> dict[str, Any] | None:
    """Emit helper enforcing the hourly cap; returns None when capped.
    On cap breach emits one deduped cap-warning carrying dropped_count."""
    if hourly_count(tenant_id) >= HOURLY_CAP:
        hour = kw.get("_hour") or "h"
        dropped = hourly_count(tenant_id)
        store_emit(
            tenant_id=tenant_id, actor_id=None, event_type="job_recovery",
            severity="warning", title="Notification hourly cap reached",
            data={"dropped_count": dropped, "cap": HOURLY_CAP},
            dedupe_key=cap_dedupe_key(tenant_id, hour),
        )
        return None
    return store_emit(**kw)


def watchlist_pairs() -> list[tuple[str, str]]:
    """All (tenant_id, issuer_ticker) watch rows — for trigger fan-out."""
    with pooled_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT tenant_id, issuer_ticker FROM notification_watchlist"
            )
            return [(r[0], r[1]) for r in cur.fetchall()]


def emit_filing_digest(
    *, tenant_id: str, issuer: str, accessions: list[str],
    title: str, audit_chain_seq: int | None = None,
) -> dict[str, Any] | None:
    """One digest event per issuer per ingest poll batch (deterministic key)."""
    if not accessions:
        return None
    return emit_notification(
        tenant_id=tenant_id, actor_id=None, event_type="filing",
        severity="info", title=title,
        data={"issuer": issuer, "accessions": sorted(accessions)},
        audit_chain_seq=audit_chain_seq,
        dedupe_key=filing_digest_key(issuer, accessions),
    )


def emit_market_move(
    *, tenant_id: str, issuer: str, change_pct: float, price: float,
    day: str,
) -> dict[str, Any] | None:
    """Market-move event with 30-min per-issuer cooldown (durable query)."""
    last = last_market_event(tenant_id, issuer)
    if last is not None:
        from datetime import datetime, timezone
        last_dt = last[0] if hasattr(last[0], "isoformat") else None
        if last_dt is not None:
            now = datetime.now(timezone.utc)
            if (now - last_dt).total_seconds() < MARKET_COOLDOWN_MIN * 60:
                return None
    band = f"{int(abs(change_pct) // 2) * 2}"
    return emit_notification(
        tenant_id=tenant_id, actor_id=None, event_type="market_move",
        severity="warning" if abs(change_pct) >= 5 else "info",
        title=f"{issuer} moved {change_pct:+.1f}% intraday",
        data={"issuer": issuer, "change_pct": round(change_pct, 4),
              "price": price},
        dedupe_key=market_dedupe_key(issuer, day, band),
    )
