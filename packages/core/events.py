from pydantic import BaseModel, Field
from datetime import datetime
from uuid import uuid4

class MarketEvent(BaseModel):
    event_id: str = Field(default_factory=lambda: str(uuid4()))
    headline: str
    timestamp: datetime
    asset_class: str
    sentiment_score: float = Field(ge=-1.0, le=1.0)

if __name__ == "__main__":
    # 1. Test a valid financial event
    valid_event = MarketEvent(
        headline="Federal Reserve raises interest rates by 50 bps",
        timestamp=datetime.now(),
        asset_class="Equities",
        sentiment_score=0.8
    )
    print("Valid Event JSON:")
    print(valid_event.model_dump_json(indent=2))

    # 2. Test an invalid event (to see the guardrails work)
    print("\nAttempting to create an invalid event...")
    try:
        invalid_event = MarketEvent(
            headline="Tech crash incoming",
            timestamp="not a real date",
            asset_class="Crypto",
            sentiment_score=1.5  # Error! Sentiment must be between -1.0 and 1.0
        )
    except Exception as e:
        print("Pydantic blocked it:\n", e)