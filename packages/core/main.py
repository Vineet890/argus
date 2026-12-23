from datetime import datetime, timezone

from packages.core.config import DEMO_DISCLAIMER
from packages.core.events import MarketEvent
from packages.core.investigation import run_investigation
from packages.core.portfolio import Portfolio, Position


def main() -> None:
    print(f"VERIDICT v0.2.0 — {DEMO_DISCLAIMER}\n")

    portfolio = Portfolio(
        name="Demo Book (Fixture)",
        is_fixture=True,
        positions=[
            Position(ticker="AAPL", quantity=10, unit_price=200),
            Position(ticker="TSLA", quantity=5, unit_price=100),
        ],
    )

    event = MarketEvent(
        headline="Apple faces new supply chain sanctions",
        timestamp=datetime.now(timezone.utc),
        asset_class="Equities",
        sentiment_score=-0.8,
        source_id="manual-cli-demo",
        data_origin="fixture",
        is_fixture=True,
    )

    report = run_investigation(event, portfolio)
    print(report.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
