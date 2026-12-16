from packages.core.entities import resolve_entities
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





def run_investigation(
    event: MarketEvent,
    portfolio: Portfolio,
    audit_log: AuditLog | None = None,
    judgment: SeverityJudgment | None = None,
    evidence: list[dict] | None = None,
) -> RiskReport:
    from packages.core.agents import ARGUS_CREW

    final_state = ARGUS_CREW.invoke(
        {
            "event": event,
            "portfolio": portfolio,
            "affected_tickers": [],
            "evidence": evidence or [],
            "judgment": judgment,
            "drop_fraction": 0.0,
            "expected_loss": 0.0,
            "loss_pct_of_portfolio": 0.0,
            "final_report": "",
        }
    )

    judgment = final_state["judgment"]

    report = RiskReport(
        event_id=event.event_id,
        headline=event.headline,
        affected_tickers=final_state["affected_tickers"],
        drop_fraction=final_state["drop_fraction"],
        severity_source=judgment.source if judgment else "unknown",
        expected_loss=final_state["expected_loss"],
        loss_pct_of_portfolio=final_state["loss_pct_of_portfolio"],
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
                    "retriever": "pgvector-hybrid-rrf-crossencoder-v1",
                    "evidence": [
                        {
                            "chunk_id": hit["id"],
                            "source_id": hit["source_id"],
                            "title": hit["title"],
                            "section": hit["section"],
                            "rerank_score": round(hit["rerank_score"], 4),
                        }
                        for hit in final_state["evidence"]
                    ],
                },
                "output": report.model_dump(mode="json"),
                "agent_report": final_state["final_report"],
            }
        )

    return report