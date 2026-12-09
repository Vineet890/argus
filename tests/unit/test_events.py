import pytest
from datetime import datetime
from pydantic import ValidationError
from packages.core.events import MarketEvent

def test_valid_market_event_creates_id():
    """Proves that a valid event is accepted and gets a unique ID."""
    event = MarketEvent(
        headline="Test headline",
        timestamp=datetime.now(),
        asset_class="Equities",
        sentiment_score=0.5
    )
    # Assert that the event_id was generated and is a 36-character string (UUID)
    assert len(event.event_id) == 36
    assert event.sentiment_score == 0.5

def test_invalid_sentiment_is_blocked():
    """Proves that a sentiment score > 1.0 raises a ValidationError."""
    with pytest.raises(ValidationError):
        MarketEvent(
            headline="Bad sentiment",
            timestamp=datetime.now(),
            asset_class="Crypto",
            sentiment_score=1.5  # This is the trap
        )

def test_invalid_timestamp_is_blocked():
    """Proves that garbage text for a timestamp is rejected."""
    with pytest.raises(ValidationError):
        MarketEvent(
            headline="Bad date",
            timestamp="not a real date",
            asset_class="Crypto",
            sentiment_score=0.0
        )