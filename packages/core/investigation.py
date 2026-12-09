from pydantic import BaseModel

from packages.core.events import MarketEvent
from packages.core.portfolio import Portfolio, stress_test


class RiskReport(BaseModel):
    event_id: str
    headline: str
    affected_tickers: list[str]
    expected_loss: float
    loss_pct_of_portfolio: float


def resolve_entities(headline: str) -> list[str]:
    """
    TEMPORARY MOCK: Maps keywords to stock tickers.
    In Phase 4, this will be replaced by GraphRAG and entity resolution.
    """
    mapping = {
        "apple": ["AAPL"],
        "tesla": ["TSLA"],
        "fed": ["AAPL", "TSLA"],
    }
    headline_lower = headline.lower()
    affected = set()
    for keyword, tickers in mapping.items():
        if keyword in headline_lower:
            affected.update(tickers)
    return sorted(list(affected))


def run_investigation(event: MarketEvent, portfolio: Portfolio) -> RiskReport:
    tickers = resolve_entities(event.headline)
    
    # Baseline assumption: any affected ticker drops 10%.
    # Later, the AI agents will determine the exact drop percentage.
    result = stress_test(portfolio, tickers, drop_fraction=0.10)
    
    return RiskReport(
        event_id=event.event_id,
        headline=event.headline,
        affected_tickers=tickers,
        expected_loss=result.expected_loss,
        loss_pct_of_portfolio=result.loss_pct_of_portfolio,
    )