from datetime import datetime

from packages.core.events import MarketEvent
from packages.core.investigation import run_investigation
from packages.core.portfolio import Portfolio, Position


def main() -> None:
    print("ARGUS v0.1.0: Running first deterministic investigation...\n")

    portfolio = Portfolio(
        name="Demo Book",
        positions=[
            Position(ticker="AAPL", quantity=10, unit_price=200.0),
            Position(ticker="TSLA", quantity=5, unit_price=100.0),
        ],
    )

    event = MarketEvent(
        headline="Apple faces new supply chain sanctions",
        timestamp=datetime.now(),
        asset_class="Equities",
        sentiment_score=-0.8,
    )

    report = run_investigation(event, portfolio)
    print(report.model_dump_json(indent=2))


if __name__ == "__main__":
    main()