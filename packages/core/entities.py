"""Deterministic, versioned entity resolution with ambiguity detection."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from packages.core.contracts import ResolutionStatus, utc_now

MAPPING_VERSION = "sec-cik-registry-v1"
MAPPING_SOURCE = "static:sec-cik-registry"


class EntityMappingEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    ticker: str
    company_name: str
    cik: str
    aliases: tuple[str, ...]
    version: str = MAPPING_VERSION
    source: str = MAPPING_SOURCE
    ambiguous_aliases: tuple[str, ...] = ()


class ResolvedEntity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticker: str
    company_name: str
    cik: str | None = None
    mapping_source: str = MAPPING_SOURCE
    mapping_version: str = MAPPING_VERSION
    match_reason: str
    confidence: float = Field(ge=0.0, le=1.0, default=1.0)


class EntityCorrection(BaseModel):
    """Append-only manual correction record; never mutates prior resolutions."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    correction_id: str
    alias: str
    tickers: list[str]
    actor_id: str
    reason: str
    version: str
    created_at: datetime = Field(default_factory=utc_now)


class EntityResolutionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ResolutionStatus
    entities: list[ResolvedEntity] = Field(default_factory=list)
    tickers: list[str] = Field(default_factory=list)
    ambiguous_candidates: list[str] = Field(default_factory=list)
    unresolved_mentions: list[str] = Field(default_factory=list)
    mapping_version: str = MAPPING_VERSION
    resolution_kind: Literal["issuer", "macro", "manual_override", "none"] = "none"


DEFAULT_ENTRIES: tuple[EntityMappingEntry, ...] = (
    EntityMappingEntry(
        ticker="AAPL",
        company_name="Apple Inc.",
        cik="0000320193",
        aliases=("apple", "aapl", "iphone", "macbook"),
        ambiguous_aliases=(),
    ),
    EntityMappingEntry(
        ticker="TSLA",
        company_name="Tesla, Inc.",
        cik="0001318605",
        aliases=("tesla", "tsla", "gigafactory"),
    ),
    EntityMappingEntry(
        ticker="MSFT",
        company_name="Microsoft Corporation",
        cik="0000789019",
        aliases=("microsoft", "msft"),
    ),
    EntityMappingEntry(
        ticker="NVDA",
        company_name="NVIDIA Corporation",
        cik="0001045810",
        aliases=("nvidia", "nvda"),
    ),
    EntityMappingEntry(
        ticker="AMZN",
        company_name="Amazon.com, Inc.",
        cik="0001018724",
        aliases=("amazon", "amzn"),
    ),
    EntityMappingEntry(
        ticker="GOOGL",
        company_name="Alphabet Inc.",
        cik="0001652044",
        aliases=("alphabet", "google", "googl", "goog"),
    ),
    EntityMappingEntry(
        ticker="META",
        company_name="Meta Platforms, Inc.",
        cik="0001326801",
        aliases=("meta platforms", "facebook", "meta"),
    ),
)

_MACRO_PATTERN = re.compile(
    r"\b(federal\s+reserve|fed|fomc|interest\s+rates?|central\s+bank)\b",
    re.IGNORECASE,
)
_AMBIGUOUS_TERMS: dict[str, tuple[str, ...]] = {
    "meta": ("META",),
    "delta": ("DAL",),
    "square": ("XYZ",),
    "block": ("XYZ",),
}
# Macro events default to the original tracked demonstration universe when no
# portfolio ticker universe is supplied, preserving existing test expectations.
DEFAULT_MACRO_UNIVERSE: tuple[str, ...] = ("AAPL", "TSLA")


class EntityMappingRegistry:
    def __init__(self, entries: tuple[EntityMappingEntry, ...] = DEFAULT_ENTRIES) -> None:
        self._entries: dict[str, EntityMappingEntry] = {e.ticker: e for e in entries}
        self._corrections: list[EntityCorrection] = []

    @property
    def corrections(self) -> list[EntityCorrection]:
        return list(self._corrections)

    def add_correction(self, correction: EntityCorrection) -> None:
        """Append a manual correction without erasing prior mapping history."""
        self._corrections.append(correction)

    def resolve(
        self,
        headline: str,
        *,
        universe: list[str] | None = None,
    ) -> EntityResolutionResult:
        text = headline.strip()
        if not text:
            return EntityResolutionResult(
                status=ResolutionStatus.UNRESOLVED,
                unresolved_mentions=["<empty headline>"],
            )

        lower = text.lower()
        found: dict[str, ResolvedEntity] = {}
        ambiguous: list[str] = []

        # Apply latest append-only manual corrections first if matching word boundary.
        for corr in reversed(self._corrections):
            pattern = re.compile(rf"\b{re.escape(corr.alias.lower())}\b")
            if pattern.search(lower):
                entities = [
                    ResolvedEntity(
                        ticker=t.upper(),
                        company_name=self._entries[t.upper()].company_name
                        if t.upper() in self._entries
                        else t.upper(),
                        cik=self._entries[t.upper()].cik
                        if t.upper() in self._entries
                        else None,
                        mapping_source=f"manual:{corr.actor_id}",
                        mapping_version=corr.version,
                        match_reason=f"manual_correction:{corr.correction_id}",
                        confidence=1.0,
                    )
                    for t in corr.tickers
                ]
                return EntityResolutionResult(
                    status=ResolutionStatus.RESOLVED,
                    entities=entities,
                    tickers=sorted({e.ticker for e in entities}),
                    mapping_version=corr.version,
                    resolution_kind="manual_override",
                )

        # Standalone ambiguous words when not disambiguated by full company name.
        for term, candidates in _AMBIGUOUS_TERMS.items():
            if re.search(rf"\b{re.escape(term)}\b", lower) and not re.search(
                r"\bmeta\s+platforms\b", lower
            ):
                if term == "meta" and "meta platforms" in lower:
                    continue
                if term in {"delta", "square", "block"}:
                    ambiguous.extend(candidates)

        for entry in self._entries.values():
            for alias in entry.aliases:
                if alias == "meta" and "meta platforms" not in lower:
                    # "meta" alone is ambiguous (e.g., "meta-analysis" vs Meta Platforms).
                    if re.search(r"\bmeta\b", lower):
                        ambiguous.append(entry.ticker)
                    continue
                if re.search(rf"\b{re.escape(alias)}\b", lower):
                    found[entry.ticker] = ResolvedEntity(
                        ticker=entry.ticker,
                        company_name=entry.company_name,
                        cik=entry.cik,
                        mapping_source=entry.source,
                        mapping_version=entry.version,
                        match_reason=f"alias:{alias}",
                        confidence=1.0,
                    )
                    break

        if _MACRO_PATTERN.search(text):
            macro_tickers = (
                sorted({t.upper() for t in universe})
                if universe
                else list(DEFAULT_MACRO_UNIVERSE)
            )
            for ticker in macro_tickers:
                if ticker not in found:
                    entry = self._entries.get(ticker)
                    found[ticker] = ResolvedEntity(
                        ticker=ticker,
                        company_name=entry.company_name if entry else ticker,
                        cik=entry.cik if entry else None,
                        mapping_source=MAPPING_SOURCE,
                        mapping_version=MAPPING_VERSION,
                        match_reason="macro:monetary_policy",
                        confidence=0.8,
                    )
            if ambiguous:
                return EntityResolutionResult(
                    status=ResolutionStatus.AMBIGUOUS,
                    entities=sorted(found.values(), key=lambda e: e.ticker),
                    tickers=sorted(found),
                    ambiguous_candidates=sorted(set(ambiguous)),
                    resolution_kind="macro",
                )
            return EntityResolutionResult(
                status=ResolutionStatus.RESOLVED,
                entities=sorted(found.values(), key=lambda e: e.ticker),
                tickers=sorted(found),
                resolution_kind="macro",
            )

        if ambiguous and not found:
            return EntityResolutionResult(
                status=ResolutionStatus.AMBIGUOUS,
                ambiguous_candidates=sorted(set(ambiguous)),
                resolution_kind="issuer",
            )

        if not found:
            # Look for ticker-like uppercase tokens that are unknown.
            unknown = sorted(set(re.findall(r"\b[A-Z]{2,5}\b", text)) - {"US", "UK", "EU", "AI", "SEC", "GDP", "CPI"})
            return EntityResolutionResult(
                status=ResolutionStatus.UNRESOLVED,
                unresolved_mentions=unknown or ["no_known_issuer"],
                resolution_kind="none",
            )

        status = ResolutionStatus.AMBIGUOUS if ambiguous else ResolutionStatus.RESOLVED
        return EntityResolutionResult(
            status=status,
            entities=sorted(found.values(), key=lambda e: e.ticker),
            tickers=sorted(found),
            ambiguous_candidates=sorted(set(ambiguous)),
            resolution_kind="issuer",
        )


DEFAULT_REGISTRY = EntityMappingRegistry()


def resolve_entities_detailed(
    headline: str, *, universe: list[str] | None = None
) -> EntityResolutionResult:
    return DEFAULT_REGISTRY.resolve(headline, universe=universe)


def resolve_entities(headline: str) -> list[str]:
    """Backwards-compatible wrapper returning sorted resolved tickers."""
    return DEFAULT_REGISTRY.resolve(headline).tickers
