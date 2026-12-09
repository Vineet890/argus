import pytest

from packages.core.portfolio import Portfolio, Position, stress_test


def make_portfolio() -> Portfolio:
    return Portfolio(
        name="Test Book",
        positions=[
            Position(ticker="AAPL", quantity=10, unit_price=200.0),
            Position(ticker="TSLA", quantity=5, unit_price=100.0),
        ],
    )


def test_total_value():
    assert make_portfolio().total_value == pytest.approx(2500.0)


def test_stress_single_ticker():
    result = stress_test(make_portfolio(), ["AAPL"], 0.10)
    assert result.affected_value == pytest.approx(2000.0)
    assert result.expected_loss == pytest.approx(200.0)
    assert result.loss_pct_of_portfolio == pytest.approx(8.0)


def test_stress_unaffected_ticker_is_zero():
    result = stress_test(make_portfolio(), ["NVDA"], 0.50)
    assert result.expected_loss == pytest.approx(0.0)


def test_invalid_drop_fraction_raises():
    with pytest.raises(ValueError):
        stress_test(make_portfolio(), ["AAPL"], 1.5)