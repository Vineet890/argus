from pydantic import BaseModel, Field


class Position(BaseModel):
    ticker: str
    quantity: float = Field(gt=0)
    unit_price: float = Field(gt=0)

    @property
    def market_value(self) -> float:
        return self.quantity * self.unit_price


class Portfolio(BaseModel):
    name: str
    positions: list[Position]

    @property
    def total_value(self) -> float:
        return sum(p.market_value for p in self.positions)


class StressResult(BaseModel):
    affected_value: float
    expected_loss: float
    loss_pct_of_portfolio: float


def stress_test(
    portfolio: Portfolio,
    affected_tickers: list[str],
    drop_fraction: float,
) -> StressResult:
    if not 0.0 <= drop_fraction <= 1.0:
        raise ValueError("drop_fraction must be between 0 and 1")

    affected = [p for p in portfolio.positions if p.ticker in affected_tickers]
    affected_value = sum(p.market_value for p in affected)
    expected_loss = affected_value * drop_fraction
    total = portfolio.total_value
    loss_pct = (expected_loss / total * 100) if total > 0 else 0.0

    return StressResult(
        affected_value=affected_value,
        expected_loss=expected_loss,
        loss_pct_of_portfolio=loss_pct,
    )