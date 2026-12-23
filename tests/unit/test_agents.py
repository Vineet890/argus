from datetime import datetime, timezone

from packages.core.agents import VERIDICT_CREW
from packages.core.contracts import WorkflowOutcome
from packages.core.events import MarketEvent
from packages.core.portfolio import Portfolio, Position
from packages.core.severity import SeverityJudgment


def test_agent_crew_offline_pipeline():
    event = MarketEvent(
        headline="Apple faces supply chain sanctions",
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
        asset_class="Equities",
        sentiment_score=-0.8,
    )
    portfolio = Portfolio(
        name="Test Book",
        positions=[Position(ticker="AAPL", quantity=10, unit_price=200)],
    )
    evidence = [
        {
            "id": 1,
            "source_id": "sec:test",
            "title": "Apple 10-K Test",
            "section": "Item 1A",
            "content": "Global supply chain disruptions could affect revenue.",
            "rerank_score": 1.0,
        }
    ]
    fixed_judgment = SeverityJudgment(
        drop_fraction=0.10,
        reason="test fixture",
        source="test:fixed",
    )

    final_state = VERIDICT_CREW.invoke(
        {
            "event": event,
            "portfolio": portfolio,
            "affected_tickers": [],
            "evidence": evidence,
            "judgment": fixed_judgment,
            "drop_fraction": None,
            "expected_loss": 0,
            "loss_pct_of_portfolio": 0,
            "final_report": "",
        }
    )

    assert final_state["affected_tickers"] == ["AAPL"]
    assert final_state["expected_loss"] > 0
    assert final_state["loss_pct_of_portfolio"] > 0
    assert final_state["outcome"] in {
        WorkflowOutcome.NO_ESCALATION,
        WorkflowOutcome.REVIEW_REQUIRED,
        WorkflowOutcome.ABSTAIN,
    }
    # Critic must never emit APPROVED automatically without human review.
    assert "APPROVED" not in final_state["final_report"]
    assert "Decision-support demonstration" in final_state["final_report"]
