from packages.core.knowledge import get_evidence
from pydantic import BaseModel

from packages.core.audit import AuditLog
from packages.core.events import MarketEvent
from packages.core.portfolio import Portfolio, stress_test
from packages.core.severity import SeverityJudgment, judge_severity


class RiskReport(BaseModel):
    event_id: str
    headline: str
    affected_tickers: list[str]
    drop_fraction: float
    severity_source: str
    expected_loss: float
    loss_pct_of_portfolio: float


def resolve_entities(headline: str) -> list[str]:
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


def run_investigation(
    event: MarketEvent,
    portfolio: Portfolio,
    audit_log: AuditLog | None = None,
    judgment: SeverityJudgment | None = None,
) -> RiskReport:
    tickers = resolve_entities(event.headline)

     # NEW: Fetch the 2 most relevant documents for this headline
    retrieved_evidence = get_evidence(event.headline, top_k=2)
    
    if judgment is None:
        judgment = judge_severity(event.headline)

    result = stress_test(portfolio, tickers, drop_fraction=judgment.drop_fraction)

    report = RiskReport(
        event_id=event.event_id,
        headline=event.headline,
        affected_tickers=tickers,
        drop_fraction=judgment.drop_fraction,
        severity_source=judgment.source,
        expected_loss=result.expected_loss,
        loss_pct_of_portfolio=result.loss_pct_of_portfolio,
    )

    if audit_log is not None:
        audit_log.append(
            {
                "inputs": {
                    "event": event.model_dump(mode="json"),
                    "portfolio": portfolio.model_dump(mode="json"),
                },
                "assumptions": {
                    "drop_fraction": judgment.drop_fraction,
                    "severity_source": judgment.source,
                    "severity_reason": judgment.reason,
                    "resolver": "mock-keyword-v1",
                },
                "output": report.model_dump(mode="json"),
            }
        )

    return report