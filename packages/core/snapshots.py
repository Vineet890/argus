"""Point-in-time snapshot selection (zero future-data leakage)."""

from __future__ import annotations

from datetime import datetime

from packages.core.contracts import DataQuality, FxSnapshot, PriceSnapshot, ensure_utc


def select_as_of_price(
    snapshots: list[PriceSnapshot],
    *,
    ticker: str,
    as_of: datetime,
    max_age_seconds: int = 86400,
) -> tuple[PriceSnapshot | None, str | None]:
    """Select the latest price snapshot with quote_time <= as_of.

    Never selects future quotes and never returns zero as a fallback price.
    """
    cutoff = ensure_utc(as_of)
    target = ticker.upper()
    eligible = [
        snap
        for snap in snapshots
        if snap.ticker.upper() == target and ensure_utc(snap.quote_time) <= cutoff
    ]
    if not eligible:
        return None, f"No price snapshot available for {target} as of {cutoff.isoformat()}."

    latest = max(eligible, key=lambda s: ensure_utc(s.quote_time))
    age_seconds = (cutoff - ensure_utc(latest.quote_time)).total_seconds()
    if latest.data_quality == DataQuality.UNAVAILABLE:
        return None, f"Price snapshot for {target} is unavailable."
    if latest.data_quality == DataQuality.STALE or age_seconds > max_age_seconds:
        return latest, (
            f"Price snapshot for {target} is stale "
            f"(age={int(age_seconds)}s > max={max_age_seconds}s)."
        )
    return latest, None


def select_as_of_fx(
    snapshots: list[FxSnapshot],
    *,
    base_currency: str,
    quote_currency: str,
    as_of: datetime,
    max_age_seconds: int = 86400,
) -> tuple[FxSnapshot | None, str | None]:
    """Select the latest FX rate snapshot with quote_time <= as_of.

    Never invents 1.0 when an FX pair is missing.
    """
    cutoff = ensure_utc(as_of)
    base = base_currency.upper()
    quote = quote_currency.upper()
    if base == quote:
        return (
            FxSnapshot(
                base_currency=base,
                quote_currency=quote,
                rate="1",  # type: ignore[arg-type]
                provider="identity",
                quote_time=cutoff,
                observed_at=cutoff,
                data_quality=DataQuality.LIVE,
                is_fixture=False,
            ),
            None,
        )

    eligible = [
        snap
        for snap in snapshots
        if snap.base_currency.upper() == base
        and snap.quote_currency.upper() == quote
        and ensure_utc(snap.quote_time) <= cutoff
    ]
    if not eligible:
        return None, f"No FX snapshot available for {base}/{quote} as of {cutoff.isoformat()}."

    latest = max(eligible, key=lambda s: ensure_utc(s.quote_time))
    age_seconds = (cutoff - ensure_utc(latest.quote_time)).total_seconds()
    if latest.data_quality == DataQuality.UNAVAILABLE:
        return None, f"FX snapshot for {base}/{quote} is unavailable."
    if latest.data_quality == DataQuality.STALE or age_seconds > max_age_seconds:
        return latest, (
            f"FX snapshot for {base}/{quote} is stale "
            f"(age={int(age_seconds)}s > max={max_age_seconds}s)."
        )
    return latest, None
