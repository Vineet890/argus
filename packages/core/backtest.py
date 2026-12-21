"""Time-aware outcome backtesting with strict zero-future-leakage checks."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from packages.core.contracts import PriceSnapshot, ensure_utc
from packages.core.snapshots import select_as_of_price


class BacktestCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    ticker: str
    event_time: datetime
    outcome_time: datetime
    predicted_drop_fraction: Decimal


class BacktestCaseResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    ticker: str
    predicted_drop: Decimal
    realized_return: Decimal | None = None
    realized_drop: Decimal | None = None
    direction_hit: bool | None = None
    abs_error: Decimal | None = None
    skipped_reason: str | None = None


class BacktestSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cases_total: int
    cases_evaluated: int
    cases_skipped: int
    mean_abs_error: Decimal | None = None
    direction_hit_rate: float | None = None
    results: list[BacktestCaseResult]


def run_backtest(
    cases: list[BacktestCase],
    price_snapshots: list[PriceSnapshot],
    *,
    max_price_age_seconds: int = 86400 * 3,
) -> BacktestSummary:
    """Compare predicted adverse impact against realized subsequent price moves.

    Strictly enforces:
    - Entry price uses `quote_time <= event_time` (no future data leakage).
    - Outcome window requires `outcome_time > event_time`.
    """
    results: list[BacktestCaseResult] = []

    for case in cases:
        ev_t = ensure_utc(case.event_time)
        out_t = ensure_utc(case.outcome_time)
        if out_t <= ev_t:
            results.append(
                BacktestCaseResult(
                    case_id=case.case_id,
                    ticker=case.ticker,
                    predicted_drop=case.predicted_drop_fraction,
                    skipped_reason="outcome_time must be strictly after event_time",
                )
            )
            continue

        entry, entry_issue = select_as_of_price(
            price_snapshots,
            ticker=case.ticker,
            as_of=ev_t,
            max_age_seconds=max_price_age_seconds,
        )
        if entry is None or entry_issue:
            results.append(
                BacktestCaseResult(
                    case_id=case.case_id,
                    ticker=case.ticker,
                    predicted_drop=case.predicted_drop_fraction,
                    skipped_reason=entry_issue or "missing entry price",
                )
            )
            continue

        exit_snap, exit_issue = select_as_of_price(
            price_snapshots,
            ticker=case.ticker,
            as_of=out_t,
            max_age_seconds=max_price_age_seconds,
        )
        if (
            exit_snap is None
            or exit_issue
            or ensure_utc(exit_snap.quote_time) <= ev_t
        ):
            results.append(
                BacktestCaseResult(
                    case_id=case.case_id,
                    ticker=case.ticker,
                    predicted_drop=case.predicted_drop_fraction,
                    skipped_reason=exit_issue or "missing post-event outcome price",
                )
            )
            continue

        realized_return = (exit_snap.price - entry.price) / entry.price
        realized_drop = max(Decimal("0"), -realized_return)
        abs_error = abs(realized_drop - case.predicted_drop_fraction)
        pred_adverse = case.predicted_drop_fraction > Decimal("0")
        real_adverse = realized_return < Decimal("0")
        results.append(
            BacktestCaseResult(
                case_id=case.case_id,
                ticker=case.ticker,
                predicted_drop=case.predicted_drop_fraction,
                realized_return=realized_return.quantize(Decimal("0.0001")),
                realized_drop=realized_drop.quantize(Decimal("0.0001")),
                direction_hit=(pred_adverse == real_adverse),
                abs_error=abs_error.quantize(Decimal("0.0001")),
            )
        )

    evaluated = [r for r in results if r.abs_error is not None]
    mae = (
        (sum((r.abs_error for r in evaluated if r.abs_error is not None), Decimal("0")) / Decimal(len(evaluated))).quantize(Decimal("0.0001"))
        if evaluated
        else None
    )
    hits = [r.direction_hit for r in evaluated if r.direction_hit is not None]
    hit_rate = (sum(1 for h in hits if h) / len(hits)) if hits else None

    return BacktestSummary(
        cases_total=len(results),
        cases_evaluated=len(evaluated),
        cases_skipped=len(results) - len(evaluated),
        mean_abs_error=mae,
        direction_hit_rate=round(hit_rate, 4) if hit_rate is not None else None,
        results=results,
    )
