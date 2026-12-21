"""MarketEvent domain model with strict validation, normalization, and idempotency."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from packages.core.contracts import SourceClass, ensure_utc, utc_now

_WS = re.compile(r"\s+")


def normalize_headline(text: str) -> str:
    return _WS.sub(" ", text.strip())


def compute_content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compute_idempotency_key(
    source_id: str,
    normalized_hash: str,
    timestamp: datetime,
) -> str:
    raw = f"{source_id}|{normalized_hash}|{ensure_utc(timestamp).isoformat()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class MarketEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(default_factory=lambda: str(uuid4()))
    headline: str = Field(min_length=1, max_length=500)
    timestamp: datetime
    asset_class: str = Field(min_length=1, max_length=64)
    sentiment_score: float = Field(ge=-1.0, le=1.0)
    source_id: str = Field(default="manual", min_length=1, max_length=256)
    source_type: SourceClass = SourceClass.MANUAL
    source_url: str | None = Field(default=None, max_length=1024)
    observed_at: datetime = Field(default_factory=utc_now)
    is_fixture: bool = False
    raw_content_hash: str = ""
    normalized_content_hash: str = ""
    idempotency_key: str = ""
    data_origin: Literal["manual", "provider", "fixture", "test"] = "manual"

    @field_validator("headline")
    @classmethod
    def check_headline_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("headline must not be blank")
        return value

    @model_validator(mode="after")
    def populate_hashes(self) -> "MarketEvent":
        object.__setattr__(self, "timestamp", ensure_utc(self.timestamp))
        object.__setattr__(self, "observed_at", ensure_utc(self.observed_at))
        if not self.raw_content_hash:
            object.__setattr__(
                self, "raw_content_hash", compute_content_hash(self.headline)
            )
        normalized = normalize_headline(self.headline)
        if not self.normalized_content_hash:
            object.__setattr__(
                self, "normalized_content_hash", compute_content_hash(normalized.lower())
            )
        if not self.idempotency_key:
            object.__setattr__(
                self,
                "idempotency_key",
                compute_idempotency_key(
                    self.source_id, self.normalized_content_hash, self.timestamp
                ),
            )
        if self.source_type in {SourceClass.FIXTURE, SourceClass.TEST}:
            object.__setattr__(self, "is_fixture", True)
        return self


if __name__ == "__main__":
    valid_event = MarketEvent(
        headline="Federal Reserve raises interest rates by 50 bps",
        timestamp=utc_now(),
        asset_class="Equities",
        sentiment_score=-0.4,
    )
    print("Valid Event JSON:")
    print(valid_event.model_dump_json(indent=2))
