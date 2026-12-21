"""Bounded, allowlist-only news/event ingestion providers."""

from __future__ import annotations

from datetime import timezone
from email.utils import parsedate_to_datetime
from typing import Iterable

from defusedxml import ElementTree as DefusedET
from defusedxml.common import DefusedXmlException

from packages.core.contracts import SourceClass, utc_now
from packages.core.events import MarketEvent
from packages.core.net_security import fetch_allowlisted_bytes


class ManualNewsProvider:
    """In-memory / manual event adapter."""

    def __init__(self, events: list[MarketEvent] | None = None) -> None:
        self._events: list[MarketEvent] = list(events or [])

    def submit(self, event: MarketEvent) -> MarketEvent:
        self._events.append(event)
        return event

    def fetch_events(self, limit: int = 20) -> list[MarketEvent]:
        return list(self._events[: max(0, min(limit, 100))])


class SafeRssNewsProvider:
    """Allowlisted HTTPS RSS reader with SSRF protection and size/count caps."""

    def __init__(
        self,
        feed_url: str,
        allowed_hosts: Iterable[str],
        *,
        source_id: str = "rss-feed",
        max_bytes: int = 512_000,
        timeout_seconds: float = 15.0,
    ) -> None:
        self._feed_url = feed_url
        self._allowed_hosts = frozenset(h.lower() for h in allowed_hosts)
        self._source_id = source_id
        self._max_bytes = max_bytes
        self._timeout = timeout_seconds

    def fetch_events(self, limit: int = 20) -> list[MarketEvent]:
        raw, _, _ = fetch_allowlisted_bytes(
            self._feed_url,
            allowed_hosts=self._allowed_hosts,
            timeout_seconds=self._timeout,
            max_bytes=self._max_bytes,
            max_redirects=2,
        )
        # Defense-in-depth check plus defusedxml parsing (blocks XXE, DTD, entity bombs).
        upper_raw = raw.upper()
        if b"<!ENTITY" in upper_raw or b"<!DOCTYPE" in upper_raw:
            raise ValueError("Refusing XML feed containing DOCTYPE or ENTITY declarations")

        try:
            root = DefusedET.fromstring(raw.decode("utf-8", errors="replace"))
        except DefusedXmlException as exc:
            raise ValueError(f"Unsafe XML feed rejected: {type(exc).__name__}") from exc
        events: list[MarketEvent] = []
        cap = max(1, min(limit, 50))
        for item in root.findall(".//item")[:cap]:
            title = (item.findtext("title") or "").strip()
            if not title:
                continue
            link = (item.findtext("link") or "").strip() or None
            pub_raw = (item.findtext("pubDate") or "").strip()
            try:
                ts = (
                    parsedate_to_datetime(pub_raw).astimezone(timezone.utc)
                    if pub_raw
                    else utc_now()
                )
            except (TypeError, ValueError):
                ts = utc_now()
            events.append(
                MarketEvent(
                    headline=title[:500],
                    timestamp=ts,
                    asset_class="Equities",
                    sentiment_score=0.0,
                    source_id=self._source_id,
                    source_type=SourceClass.NEWS,
                    source_url=link[:1024] if link else None,
                    data_origin="provider",
                )
            )
        return events
