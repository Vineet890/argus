from packages.core.investigation import run_investigation, RiskReport
from packages.core.severity import SeverityJudgment
from datetime import datetime, timezone

import pytest

from packages.core.audit import AuditLog
from packages.core.events import MarketEvent
from packages.core.investigation import run_investigation
from packages.core.portfolio import Portfolio, Position

FIXED = SeverityJudgment(drop_fraction=0.10, reason="test fixture", source="test:fixed")

EVIDENCE = [
    {
        "id": 1,
        "content": "Supply chain sanctions could reduce revenue.",
        "section": "Item 1A. Risk Factors",
        "source_id": "sec:test",
        "title": "Test Filing",
        "metadata": {"ticker": "AAPL"},
        "rerank_score": 1.0,
    }
]

def make_inputs(headline: str):
    event = MarketEvent(
        headline=headline,
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
        asset_class="Equities",
        sentiment_score=-0.5,
    )
    portfolio = Portfolio(
        name="Test Book",
        positions=[
            Position(ticker="AAPL", quantity=10, unit_price=200.0),
            Position(ticker="TSLA", quantity=5, unit_price=100.0),
        ],
    )
    return event, portfolio


def test_apple_event_loss():
    event, portfolio = make_inputs("Apple faces sanctions")
    report = run_investigation(event, portfolio,judgment=FIXED)
    assert report.affected_tickers == ["AAPL"]
    assert report.expected_loss == pytest.approx(200.0)


def test_fed_event_hits_all_tickers():
    event, portfolio = make_inputs("Fed raises rates sharply")
    report = run_investigation(event, portfolio,judgment=FIXED, evidence=EVIDENCE)
    assert report.affected_tickers == ["AAPL", "TSLA"]
    assert report.expected_loss == pytest.approx(250.0)


def test_investigation_writes_verifiable_record():
    event, portfolio = make_inputs("Apple faces sanctions")
    log = AuditLog()
    run_investigation(event, portfolio, log,judgment=FIXED, evidence=EVIDENCE)
    assert len(log.records) == 1
    assert log.verify() is True


def test_replay_produces_identical_hash():
    event, portfolio = make_inputs("Apple faces sanctions")
    log_a, log_b = AuditLog(), AuditLog()
    run_investigation(event, portfolio, log_a,judgment=FIXED, evidence=EVIDENCE)
    run_investigation(event, portfolio, log_b,judgment=FIXED, evidence=EVIDENCE)
    assert log_a.records[0].record_hash == log_b.records[0].record_hash