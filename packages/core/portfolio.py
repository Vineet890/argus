"""Deterministic Decimal portfolio and consequence calculation engine.

The LLM never calculates monetary figures. All arithmetic uses Python's Decimal
with explicit ROUND_HALF_EVEN rounding and fails closed on missing, stale,
unsupported, or mismatched currency inputs.
"""

from __future__ import annotations

from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from packages.core.contracts import (
    CalculationRun,
    DataQuality,
    FxSnapshot,
    PortfolioSnapshot,
    PositionSnapshot,
    PriceSnapshot,
    ensure_utc,
)

MONEY_QUANT = Decimal("0.01")
PCT_QUANT = Decimal("0.0001")
FORMULA_VERSION = "consequence-decimal-v1.0"
ROUNDING_MODE = "ROUND_HALF_EVEN"


def _to_decimal(value: Decimal | int | str | float) -> Decimal:
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("decimal value must be finite")
        return value
    if isinstance(value, bool):
        raise ValueError("boolean is not a valid numeric value")
    try:
        dec = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"invalid decimal value: {value!r}") from exc
    if not dec.is_finite():
        raise ValueError("decimal value must be finite")
    return dec


def round_money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_QUANT, rounding=ROUND_HALF_EVEN)


def round_pct(value: Decimal) -> Decimal:
    return value.quantize(PCT_QUANT, rounding=ROUND_HALF_EVEN)


class Position(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticker: str = Field(min_length=1, max_length=24)
    quantity: Decimal = Field(gt=Decimal("0"))
    unit_price: Decimal = Field(gt=Decimal("0"))
    currency: str = Field(default="USD", min_length=3, max_length=3)

    @field_validator("quantity", "unit_price", mode="before")
    @classmethod
    def coerce_decimal(cls, value: Any) -> Decimal:
        return _to_decimal(value)

    @property
    def market_value(self) -> Decimal:
        return round_money(self.quantity * self.unit_price)


class Portfolio(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=128)
    positions: list[Position] = Field(default_factory=list, max_length=500)
    base_currency: str = Field(default="USD", min_length=3, max_length=3)
    is_fixture: bool = True

    @property
    def total_value(self) -> Decimal:
        total = sum((p.market_value for p in self.positions), start=Decimal("0.00"))
        return round_money(total)

    def to_snapshot(self, as_of: datetime | None = None, source: str = "fixture:inline") -> PortfolioSnapshot:
        from packages.core.contracts import utc_now

        return PortfolioSnapshot(
            portfolio_name=self.name,
            base_currency=self.base_currency,
            as_of=ensure_utc(as_of) if as_of else utc_now(),
            source=source,
            is_fixture=self.is_fixture,
            positions=[
                PositionSnapshot(
                    ticker=p.ticker,
                    quantity=p.quantity,
                    unit_price=p.unit_price,
                    currency=p.currency,
                    instrument_type="equity",
                )
                for p in self.positions
            ],
        )


class StressResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    affected_value: Decimal
    expected_loss: Decimal
    loss_pct_of_portfolio: Decimal
    currency: str = "USD"
    formula_version: str = FORMULA_VERSION
    rounding_mode: str = ROUNDING_MODE


def stress_test(
    portfolio: Portfolio,
    affected_tickers: list[str],
    drop_fraction: Decimal | float | int | str,
) -> StressResult:
    """Deterministic single-currency equity shock calculation using Decimal."""
    drop = _to_decimal(drop_fraction)
    if drop < Decimal("0") or drop > Decimal("1"):
        raise ValueError("drop_fraction must be between 0 and 1")

    affected_set = {ticker.upper() for ticker in affected_tickers}
    for pos in portfolio.positions:
        if pos.currency.upper() != portfolio.base_currency.upper():
            raise ValueError(
                f"Currency mismatch for {pos.ticker}: {pos.currency} != {portfolio.base_currency}. "
                "Use compute_consequence with explicit FX snapshots."
            )

    affected_value = round_money(
        sum(
            (p.market_value for p in portfolio.positions if p.ticker.upper() in affected_set),
            start=Decimal("0.00"),
        )
    )
    expected_loss = round_money(affected_value * drop)
    total = portfolio.total_value
    loss_pct = (
        round_pct((expected_loss / total) * Decimal("100"))
        if total > Decimal("0")
        else Decimal("0.0000")
    )

    return StressResult(
        affected_value=affected_value,
        expected_loss=expected_loss,
        loss_pct_of_portfolio=loss_pct,
        currency=portfolio.base_currency,
    )


def compute_consequence(
    *,
    portfolio_snapshot: PortfolioSnapshot,
    affected_tickers: list[str],
    impact_fraction: Decimal | float | str | None,
    as_of: datetime,
    price_snapshots: list[PriceSnapshot],
    fx_snapshots: list[FxSnapshot],
    max_price_age_seconds: int = 86400,
    max_fx_age_seconds: int = 86400,
    allow_fixture_prices: bool = False,
) -> CalculationRun:
    """Point-in-time, multi-currency Decimal consequence computation.

    Fails closed by populating `data_issues` instead of inventing zero prices,
    1.0 FX rates, or values for unsupported/short/stale instruments.
    """
    from packages.core.snapshots import select_as_of_fx, select_as_of_price

    cutoff = ensure_utc(as_of)
    base_ccy = portfolio_snapshot.base_currency.upper()
    affected_set = {t.upper() for t in affected_tickers}
    issues: list[str] = []
    price_ids: dict[str, str] = {}
    fx_ids: dict[str, str] = {}
    position_details: dict[str, dict[str, str]] = {}
    used_fixture = portfolio_snapshot.is_fixture
    used_stale = False

    if impact_fraction is None:
        return CalculationRun(
            base_currency=base_ccy,
            portfolio_snapshot_id=portfolio_snapshot.snapshot_id,
            data_issues=["Missing validated impact_fraction; cannot compute loss."],
            used_fixture_data=used_fixture,
        )

    drop = _to_decimal(impact_fraction)
    if drop < Decimal("0") or drop > Decimal("1"):
        return CalculationRun(
            base_currency=base_ccy,
            portfolio_snapshot_id=portfolio_snapshot.snapshot_id,
            data_issues=[f"impact_fraction out of range [0, 1]: {drop}"],
            used_fixture_data=used_fixture,
        )

    total_value = Decimal("0.00")
    affected_value = Decimal("0.00")

    for pos in portfolio_snapshot.positions:
        ticker = pos.ticker.upper()
        if pos.instrument_type == "unsupported":
            issues.append(f"Unsupported instrument type for {ticker}.")
            continue
        if pos.quantity <= Decimal("0"):
            issues.append(
                f"Zero or short position quantity ({pos.quantity}) not supported for {ticker}."
            )
            continue

        price_snap, price_issue = select_as_of_price(
            price_snapshots, ticker=ticker, as_of=cutoff, max_age_seconds=max_price_age_seconds
        )
        if price_snap is None:
            issues.append(price_issue or f"Missing price snapshot for {ticker}.")
            continue
        if price_snap.data_quality == DataQuality.STALE or price_issue:
            used_stale = True
            issues.append(price_issue or f"Stale price snapshot for {ticker}.")
            continue
        if price_snap.is_fixture:
            used_fixture = True
            if not allow_fixture_prices:
                issues.append(f"Price snapshot for {ticker} is fixture data.")
                continue

        price_ids[ticker] = price_snap.snapshot_id
        raw_val = pos.quantity * price_snap.price
        pos_ccy = price_snap.currency.upper()
        fx_rate = Decimal("1")

        if pos_ccy != base_ccy:
            fx_snap, fx_issue = select_as_of_fx(
                fx_snapshots,
                base_currency=pos_ccy,
                quote_currency=base_ccy,
                as_of=cutoff,
                max_age_seconds=max_fx_age_seconds,
            )
            if fx_snap is None:
                issues.append(
                    fx_issue or f"Missing FX rate {pos_ccy}/{base_ccy} for {ticker}."
                )
                continue
            if fx_snap.data_quality == DataQuality.STALE or fx_issue:
                used_stale = True
                issues.append(fx_issue or f"Stale FX rate {pos_ccy}/{base_ccy}.")
                continue
            if fx_snap.is_fixture:
                used_fixture = True
                if not allow_fixture_prices:
                    issues.append(f"FX snapshot {pos_ccy}/{base_ccy} is fixture data.")
                    continue
            fx_rate = fx_snap.rate
            fx_ids[f"{pos_ccy}/{base_ccy}"] = fx_snap.snapshot_id

        normalized_val = round_money(raw_val * fx_rate)
        total_value += normalized_val
        if ticker in affected_set:
            affected_value += normalized_val
        position_details[ticker] = {
            "quantity": format(pos.quantity, "f"),
            "price": format(price_snap.price, "f"),
            "price_currency": pos_ccy,
            "fx_rate": format(fx_rate, "f"),
            "market_value_base": format(normalized_val, "f"),
            "affected": str(ticker in affected_set).lower(),
        }

    total_value = round_money(total_value)
    affected_value = round_money(affected_value)
    expected_loss = round_money(affected_value * drop) if not issues else Decimal("0.00")
    loss_pct = (
        round_pct((expected_loss / total_value) * Decimal("100"))
        if (not issues and total_value > Decimal("0"))
        else Decimal("0.0000")
    )

    return CalculationRun(
        formula_version=FORMULA_VERSION,
        rounding_mode=ROUNDING_MODE,
        base_currency=base_ccy,
        portfolio_snapshot_id=portfolio_snapshot.snapshot_id,
        price_snapshot_ids=price_ids,
        fx_snapshot_ids=fx_ids,
        impact_fraction=drop,
        total_portfolio_value=total_value,
        affected_value=affected_value,
        expected_loss=expected_loss,
        loss_pct_of_portfolio=loss_pct,
        intermediates={"positions": position_details},
        data_issues=issues,
        used_fixture_data=used_fixture,
        used_stale_data=used_stale,
    )
