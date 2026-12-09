from datetime import datetime

from packages.core.agents import ARGUS_CREW
from packages.core.events import MarketEvent
from packages.core.portfolio import Portfolio, Position


def test_agent_crew_real_integration():
    event = MarketEvent(
        headline="Apple faces supply chain sanctions",
        timestamp=datetime.now(),
        asset_class="Equities",
        sentiment_score=-0.8,
    )
    
    portfolio = Portfolio(
        name="Test Book",
        positions=[
            Position(ticker="AAPL", quantity=10, unit_price=200.0),
        ],
    )
    
    final_state = ARGUS_CREW.invoke({
        "event": event,
        "portfolio": portfolio,
        "affected_tickers": [],
        "evidence": [],
        "judgment": None,
        "drop_fraction": 0.0,
        "expected_loss": 0.0,
        "loss_pct_of_portfolio": 0.0,
        "final_report": "",
    })
    
    # Verify the Scout found the ticker
    assert final_state["affected_tickers"] == ["AAPL"]
    
    # Verify the Quant calculated something
    assert final_state["expected_loss"] > 0
    assert final_state["loss_pct_of_portfolio"] > 0
    
    # Verify the Critic assembled a report
    assert "APPROVED" in final_state["final_report"] or "FLAGGED" in final_state["final_report"]