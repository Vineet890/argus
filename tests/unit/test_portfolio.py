from decimal import Decimal

import pytest

from packages.core.portfolio import Portfolio, Position, stress_test


def make_portfolio() -> Portfolio:
    return Portfolio(
        name="Test Book",
        positions=[
            Position(ticker="AAPL", quantity=10, unit_price=200),
            Position(ticker="TSLA", quantity=5, unit_price=100),
        ],
    )


def test_total_value():
    assert make_portfolio().total_value == Decimal("2500.00")


def test_stress_single_ticker():
    result = stress_test(make_portfolio(), ["AAPL"], Decimal("0.10"))
    assert result.affected_value == Decimal("2000.00")
    assert result.expected_loss == Decimal("200.00")
    assert result.loss_pct_of_portfolio == Decimal("8.0000")


def test_stress_unaffected_ticker_is_zero():
    result = stress_test(make_portfolio(), ["NVDA"], Decimal("0.50"))
    assert result.expected_loss == Decimal("0.00")


def test_invalid_drop_fraction_raises():
    with pytest.raises(ValueError):
        stress_test(make_portfolio(), ["AAPL"], Decimal("1.5"))


def test_currency_mismatch_fails_closed():
    portfolio = Portfolio(
        name="Mixed Book",
        base_currency="USD",
        positions=[Position(ticker="SAP", quantity=10, unit_price=100, currency="EUR")],
    )
    with pytest.raises(ValueError, match="Currency mismatch"):
        stress_test(portfolio, ["SAP"], Decimal("0.10"))
