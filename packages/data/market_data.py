"""Market data & FX provider adapters.

Experimental/delayed public sources (e.g., Stooq) are disabled by default and
clearly labelled as delayed prototype data rather than exchange-grade feeds.
"""

from __future__ import annotations

import csv
import hashlib
import io
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from packages.core.contracts import DataQuality, FxSnapshot, PriceSnapshot, utc_now
from packages.core.net_security import fetch_allowlisted_bytes
from packages.core.snapshots import select_as_of_fx, select_as_of_price

STOOQ_ALLOWED_HOSTS = frozenset({"stooq.com"})


class InMemoryMarketDataProvider:
    """Deterministic snapshot provider for tests and fixture demonstrations."""

    def __init__(self, snapshots: list[PriceSnapshot] | None = None) -> None:
        self._snapshots: list[PriceSnapshot] = list(snapshots or [])

    def add(self, snapshot: PriceSnapshot) -> None:
        self._snapshots.append(snapshot)

    def get_price(self, ticker: str, as_of: datetime | None = None) -> PriceSnapshot | None:
        snap, issue = select_as_of_price(
            self._snapshots,
            ticker=ticker,
            as_of=as_of or utc_now(),
        )
        if issue and snap is None:
            return None
        return snap


class InMemoryFxRateProvider:
    """Deterministic FX snapshot provider (returns None on missing pair)."""

    def __init__(self, snapshots: list[FxSnapshot] | None = None) -> None:
        self._snapshots: list[FxSnapshot] = list(snapshots or [])

    def add(self, snapshot: FxSnapshot) -> None:
        self._snapshots.append(snapshot)

    def get_rate(
        self, base_currency: str, quote_currency: str, as_of: datetime | None = None
    ) -> FxSnapshot | None:
        snap, issue = select_as_of_fx(
            self._snapshots,
            base_currency=base_currency,
            quote_currency=quote_currency,
            as_of=as_of or utc_now(),
        )
        if issue and snap is None:
            return None
        return snap


class DelayedStooqPrototypeProvider:
    """Prototype delayed-quote adapter (disabled unless explicitly opted in).

    Verify current provider terms, reliability, and redistribution rights before
    any non-demonstration use. Not exchange-grade real-time market data.
    """

    def __init__(self, enabled: bool = False, timeout_seconds: float = 10.0) -> None:
        self._enabled = enabled
        self._timeout = timeout_seconds

    def get_price(self, ticker: str, as_of: datetime | None = None) -> PriceSnapshot | None:
        if not self._enabled:
            return None
        clean = "".join(ch for ch in ticker.lower() if ch.isalnum() or ch in {"-", "."})
        if not clean:
            return None
        symbol = f"{clean}.us" if "." not in clean else clean
        url = f"https://stooq.com/q/l/?s={symbol}&f=sd2t2ohlcv&h&e=csv"
        raw, _, _ = fetch_allowlisted_bytes(
            url,
            allowed_hosts=STOOQ_ALLOWED_HOSTS,
            timeout_seconds=self._timeout,
            max_bytes=16384,
            max_redirects=2,
        )
        text = raw.decode("utf-8", errors="replace")
        rows = list(csv.DictReader(io.StringIO(text)))
        if not rows:
            return None
        row = rows[0]
        close_str = (row.get("Close") or "").strip()
        date_str = (row.get("Date") or "").strip()
        if not close_str or close_str.upper() == "N/D":
            return None
        try:
            price = Decimal(close_str)
            quote_time = datetime.fromisoformat(date_str).replace(tzinfo=timezone.utc)
        except (InvalidOperation, ValueError):
            return None

        return PriceSnapshot(
            ticker=ticker.upper(),
            price=price,
            currency="USD",
            provider="stooq-delayed-prototype",
            quote_time=quote_time,
            observed_at=utc_now(),
            adjustment_status="unknown",
            data_quality=DataQuality.DELAYED,
            is_fixture=False,
            is_delayed=True,
            raw_response_hash=hashlib.sha256(raw).hexdigest(),
        )


def check_watched_market_moves(
    provider: "DelayedStooqPrototypeProvider | None" = None,
) -> int:
    """Poll watched issuers; emit market_move notifications on |Δ| ≥ 2%.

    First real caller of emit_market_move. Only runs when
    VERIDICT_MARKET_ADAPTER_ENABLED=true — Stooq stays disabled by default.
    Returns count of events emitted. Fail-open per issuer.
    """
    import os

    if os.getenv("VERIDICT_MARKET_ADAPTER_ENABLED", "").strip().lower() not in {
        "1", "true", "yes",
    }:
        return 0
    from packages.db import notifications as notif

    prov = provider or DelayedStooqPrototypeProvider(enabled=True)
    emitted = 0
    day = utc_now().date().isoformat()
    for tenant_id, ticker in notif.watchlist_pairs():
        try:
            snap = prov.get_price(ticker)
            if snap is None:
                continue
            last = notif.last_market_event(tenant_id, ticker)
            base = None
            if last is not None:
                # last[0] is created_at; fetch prior price via a second query
                base = _last_move_price(tenant_id, ticker)
            if base is None or base == 0:
                continue
            change = float((snap.price - base) / base * 100)
            if abs(change) >= 2.0:
                if notif.emit_market_move(
                    tenant_id=tenant_id, issuer=ticker,
                    change_pct=change, price=float(snap.price), day=day,
                ):
                    emitted += 1
        except Exception:  # noqa: BLE001 -- fail-open per issuer
            continue
    return emitted


def _last_move_price(tenant_id: str, issuer: str):
    from packages.db.connection import pooled_connection

    with pooled_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT (data->>'price')::float FROM notification_events
               WHERE tenant_id=%s AND event_type='market_move'
                 AND data->>'issuer'=%s
               ORDER BY created_at DESC LIMIT 1""",
            (tenant_id, issuer),
        )
        row = cur.fetchone()
    return row[0] if row else None
