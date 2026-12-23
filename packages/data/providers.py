"""Narrow source-adapter interfaces for VERIDICT."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from packages.core.contracts import FxSnapshot, PriceSnapshot
from packages.core.events import MarketEvent


class SecFilingProvider(Protocol):
    def fetch_latest_10k(self, cik: str) -> dict: ...


class NewsEventProvider(Protocol):
    def fetch_events(self, limit: int = 20) -> list[MarketEvent]: ...


class MarketDataProvider(Protocol):
    def get_price(self, ticker: str, as_of: datetime | None = None) -> PriceSnapshot | None: ...


class FxRateProvider(Protocol):
    def get_rate(
        self, base_currency: str, quote_currency: str, as_of: datetime | None = None
    ) -> FxSnapshot | None: ...
