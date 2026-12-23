"""Strict Pydantic v2 domain contracts for VERIDICT trust boundaries."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_json_bytes(data: Any) -> bytes:
    def _default(obj: Any) -> Any:
        if isinstance(obj, Decimal):
            return format(obj, "f")
        if isinstance(obj, datetime):
            return ensure_utc(obj).isoformat()
        if isinstance(obj, StrEnum):
            return obj.value
        raise TypeError(f"Unsupported type for canonical JSON: {type(obj).__name__}")

    return json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=_default,
    ).encode("utf-8")


class SourceClass(StrEnum):
    SEC_FILING = "sec_10k"
    NEWS = "news"
    MANUAL = "manual"
    LIVE_MARKET = "live_market"
    DELAYED_MARKET = "delayed_market"
    FIXTURE = "fixture"
    TEST = "test"


class WorkflowOutcome(StrEnum):
    NO_ESCALATION = "NO_ESCALATION"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    ABSTAIN = "ABSTAIN"
    REJECTED = "REJECTED"
    APPROVED = "APPROVED"
    FAILED = "FAILED"


class RiskCategory(StrEnum):
    SUPPLY_CHAIN = "SUPPLY_CHAIN"
    REGULATORY_SANCTIONS = "REGULATORY_SANCTIONS"
    LITIGATION = "LITIGATION"
    MACRO_RATES = "MACRO_RATES"
    CURRENCY_FX = "CURRENCY_FX"
    LIQUIDITY = "LIQUIDITY"
    CYBER_INCIDENT = "CYBER_INCIDENT"
    OPERATIONAL = "OPERATIONAL"
    MARKET_NEWS = "MARKET_NEWS"
    OTHER = "OTHER"
    UNKNOWN = "UNKNOWN"


class ResolutionStatus(StrEnum):
    RESOLVED = "RESOLVED"
    AMBIGUOUS = "AMBIGUOUS"
    UNRESOLVED = "UNRESOLVED"


class PolicyFlag(StrEnum):
    ENTITY_UNRESOLVED = "ENTITY_UNRESOLVED"
    ENTITY_AMBIGUOUS = "ENTITY_AMBIGUOUS"
    INVALID_CITATIONS = "INVALID_CITATIONS"
    MODEL_ABSTAIN = "MODEL_ABSTAIN"
    MISSING_IMPACT = "MISSING_IMPACT"
    DATA_QUALITY_ISSUE = "DATA_QUALITY_ISSUE"
    STALE_DATA = "STALE_DATA"
    PROVIDER_FALLBACK = "PROVIDER_FALLBACK"
    MISSING_EVIDENCE = "MISSING_EVIDENCE"
    SOURCE_CONFLICT = "SOURCE_CONFLICT"
    FIXTURE_DATA = "FIXTURE_DATA"
    HIGH_IMPACT = "HIGH_IMPACT"
    ELEVATED_IMPACT = "ELEVATED_IMPACT"
    HIGH_PORTFOLIO_LOSS = "HIGH_PORTFOLIO_LOSS"
    ELEVATED_PORTFOLIO_LOSS = "ELEVATED_PORTFOLIO_LOSS"
    RETRIEVAL_FAILED = "RETRIEVAL_FAILED"
    INJECTION_SUSPECTED = "INJECTION_SUSPECTED"


class DataQuality(StrEnum):
    LIVE = "LIVE"
    DELAYED = "DELAYED"
    FIXTURE = "FIXTURE"
    STALE = "STALE"
    UNAVAILABLE = "UNAVAILABLE"


class Role(StrEnum):
    VIEWER = "viewer"
    ANALYST = "analyst"
    APPROVER = "approver"
    ADMIN = "admin"


ROLE_RANK: dict[Role, int] = {
    Role.VIEWER: 1,
    Role.ANALYST: 2,
    Role.APPROVER: 3,
    Role.ADMIN: 4,
}


class Actor(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    actor_id: str = Field(min_length=1, max_length=128)
    actor_type: Literal["user", "service", "system", "mcp_client"] = "user"
    role: Role
    tenant_id: str = Field(default="default", min_length=1, max_length=64)
    username: str | None = Field(default=None, max_length=128)


class EvidenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(min_length=1, max_length=32)
    chunk_id: int | None = None
    document_id: int | None = None
    source_id: str = Field(min_length=1, max_length=256)
    title: str = Field(min_length=1, max_length=512)
    section: str | None = Field(default=None, max_length=512)
    locator: str | None = Field(default=None, max_length=128)
    content: str = Field(max_length=20000)
    content_hash: str | None = Field(default=None, max_length=128)
    url: str | None = Field(default=None, max_length=1024)
    published_at: datetime | None = None
    retrieved_at: datetime | None = None
    source_type: str = Field(default="sec_10k", max_length=64)
    is_fixture: bool = False
    rrf_score: float | None = None
    rerank_score: float | None = None
    channel_ranks: dict[str, int] = Field(default_factory=dict)


class ModelAssessment(BaseModel):
    """Strict validated LLM output contract (schema v1.0).

    `impact_fraction` is the model's bounded estimate of adverse one-day price
    impact fraction in [0, 1] under the supplied evidence. It is NOT a
    probability of the event occurring.
    `assessment_confidence` is informational only until empirically calibrated
    and must never independently suppress a review gate.
    """

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    risk_category: RiskCategory = RiskCategory.UNKNOWN
    impact_fraction: float | None = Field(default=None, ge=0.0, le=1.0)
    assessment_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    rationale: str = Field(min_length=1, max_length=1000)
    evidence_refs: list[str] = Field(default_factory=list, max_length=20)
    uncertainties: list[str] = Field(default_factory=list, max_length=10)
    abstain: bool = False
    abstain_reason: str | None = Field(default=None, max_length=500)

    @field_validator("impact_fraction", "assessment_confidence")
    @classmethod
    def check_finite(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("numeric value must be finite")
        return value

    @field_validator("uncertainties")
    @classmethod
    def check_uncertainty_length(cls, items: list[str]) -> list[str]:
        for item in items:
            if len(item) > 300:
                raise ValueError("each uncertainty string must be <= 300 characters")
        return items

    @model_validator(mode="after")
    def check_abstain_consistency(self) -> "ModelAssessment":
        if not self.abstain and self.impact_fraction is None:
            raise ValueError("non-abstaining assessment must include impact_fraction")
        if self.abstain and not self.abstain_reason:
            raise ValueError("abstaining assessment must include abstain_reason")
        return self


class PriceSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    snapshot_id: str = Field(default_factory=lambda: str(uuid4()))
    ticker: str = Field(min_length=1, max_length=24)
    price: Decimal = Field(gt=Decimal("0"))
    currency: str = Field(default="USD", min_length=3, max_length=3)
    provider: str = Field(min_length=1, max_length=64)
    quote_time: datetime
    observed_at: datetime = Field(default_factory=utc_now)
    adjustment_status: Literal["adjusted", "unadjusted", "unknown"] = "unadjusted"
    data_quality: DataQuality = DataQuality.FIXTURE
    is_fixture: bool = False
    is_delayed: bool = False
    raw_response_hash: str | None = Field(default=None, max_length=128)


class FxSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    snapshot_id: str = Field(default_factory=lambda: str(uuid4()))
    base_currency: str = Field(min_length=3, max_length=3)
    quote_currency: str = Field(min_length=3, max_length=3)
    rate: Decimal = Field(gt=Decimal("0"))
    provider: str = Field(min_length=1, max_length=64)
    quote_time: datetime
    observed_at: datetime = Field(default_factory=utc_now)
    data_quality: DataQuality = DataQuality.FIXTURE
    is_fixture: bool = False
    raw_response_hash: str | None = Field(default=None, max_length=128)


class PositionSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    position_id: str = Field(default_factory=lambda: str(uuid4()))
    ticker: str = Field(min_length=1, max_length=24)
    quantity: Decimal
    unit_price: Decimal | None = None
    currency: str = Field(default="USD", min_length=3, max_length=3)
    instrument_type: Literal["equity", "etf", "unsupported"] = "equity"


class PortfolioSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    snapshot_id: str = Field(default_factory=lambda: str(uuid4()))
    portfolio_name: str = Field(min_length=1, max_length=128)
    base_currency: str = Field(default="USD", min_length=3, max_length=3)
    as_of: datetime = Field(default_factory=utc_now)
    source: str = Field(default="fixture:manual", max_length=128)
    is_fixture: bool = True
    positions: list[PositionSnapshot] = Field(default_factory=list, max_length=500)

    def content_hash(self) -> str:
        return hashlib.sha256(
            canonical_json_bytes(self.model_dump(mode="json", exclude={"snapshot_id"}))
        ).hexdigest()


class CalculationRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    calculation_id: str = Field(default_factory=lambda: str(uuid4()))
    formula_version: str = "consequence-decimal-v1.0"
    rounding_mode: str = "ROUND_HALF_EVEN"
    base_currency: str = "USD"
    portfolio_snapshot_id: str | None = None
    price_snapshot_ids: dict[str, str] = Field(default_factory=dict)
    fx_snapshot_ids: dict[str, str] = Field(default_factory=dict)
    impact_fraction: Decimal | None = None
    total_portfolio_value: Decimal = Decimal("0.00")
    affected_value: Decimal = Decimal("0.00")
    expected_loss: Decimal = Decimal("0.00")
    loss_pct_of_portfolio: Decimal = Decimal("0.0000")
    intermediates: dict[str, Any] = Field(default_factory=dict)
    data_issues: list[str] = Field(default_factory=list)
    used_fixture_data: bool = False
    used_stale_data: bool = False


class PolicyVersion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str = Field(min_length=1, max_length=64)
    effective_at: datetime = Field(default_factory=utc_now)
    author: str = Field(default="system", max_length=128)
    review_drop_threshold: Decimal = Field(
        default=Decimal("0.20"), ge=Decimal("0"), le=Decimal("1")
    )
    high_drop_threshold: Decimal = Field(
        default=Decimal("0.50"), ge=Decimal("0"), le=Decimal("1")
    )
    review_loss_pct_threshold: Decimal = Field(
        default=Decimal("15.0"), ge=Decimal("0"), le=Decimal("100")
    )
    high_loss_pct_threshold: Decimal = Field(
        default=Decimal("30.0"), ge=Decimal("0"), le=Decimal("100")
    )
    max_price_age_seconds: int = Field(default=86400, ge=60, le=7 * 86400)
    max_fx_age_seconds: int = Field(default=86400, ge=60, le=7 * 86400)
    require_citations_for_no_escalation: bool = True
    require_human_approval_on_fallback: bool = True
    require_human_approval_on_ambiguity: bool = True
    require_human_approval_on_fixture: bool = False
    separation_of_duties: bool = True
    description: str = Field(
        default="Provisional baseline thresholds — review before production use.",
        max_length=500,
    )

    def content_hash(self) -> str:
        return hashlib.sha256(
            canonical_json_bytes(self.model_dump(mode="json"))
        ).hexdigest()


class PolicyEvaluation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: WorkflowOutcome
    policy_version: str
    policy_hash: str
    reasons: list[str] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    requires_human_review: bool = False


class ApprovalAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_id: str = Field(default_factory=lambda: str(uuid4()))
    investigation_id: str = Field(min_length=1, max_length=128)
    actor_id: str = Field(min_length=1, max_length=128)
    actor_role: Role
    decision: Literal["approve", "reject", "request_more_evidence"]
    reason: str = Field(min_length=3, max_length=1000)
    prior_outcome: WorkflowOutcome
    resulting_outcome: WorkflowOutcome
    idempotency_key: str = Field(min_length=1, max_length=128)
    created_at: datetime = Field(default_factory=utc_now)


class ReplayRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    replay_id: str = Field(default_factory=lambda: str(uuid4()))
    original_investigation_id: str
    mode: Literal["exact", "re_evaluate"]
    exact_match: bool
    code_version: str = "0.2.0"
    policy_version: str
    model_id: str | None = None
    prompt_version: str | None = None
    original_outcome: WorkflowOutcome
    replay_outcome: WorkflowOutcome
    original_expected_loss: Decimal | None = None
    replay_expected_loss: Decimal | None = None
    diffs: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)
