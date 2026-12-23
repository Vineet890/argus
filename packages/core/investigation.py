"""Investigation runner and RiskReport contract."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from packages.core.audit import AuditLog
from packages.core.config import DEMO_DISCLAIMER
from packages.core.contracts import PolicyVersion, WorkflowOutcome
from packages.core.entities import MAPPING_VERSION
from packages.core.events import MarketEvent
from packages.core.policy import DEFAULT_POLICY
from packages.core.portfolio import Portfolio
from packages.core.severity import SeverityJudgment


class RiskReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str
    headline: str
    affected_tickers: list[str]
    drop_fraction: float | None = None
    severity_source: str
    expected_loss: Decimal = Decimal("0.00")
    loss_pct_of_portfolio: Decimal = Decimal("0.0000")
    outcome: WorkflowOutcome = WorkflowOutcome.ABSTAIN
    policy_version: str = DEFAULT_POLICY.version
    policy_reasons: list[str] = Field(default_factory=list)
    policy_flags: list[str] = Field(default_factory=list)
    resolution_status: str = "RESOLVED"
    used_fixture_data: bool = True
    fallback_used: bool = False
    fallback_reason: str | None = None
    model_provider: str = "groq"
    model_id: str = "unknown"
    prompt_version: str = "severity-v1.0"
    schema_version: str = "1.0"
    request_hash: str | None = None
    response_hash: str | None = None
    disclaimer: str = DEMO_DISCLAIMER
    evidence_provenance: list[dict[str, Any]] = Field(default_factory=list)
    agent_report: str = ""


def _evidence_provenance(hits: list[dict]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for idx, hit in enumerate(hits, start=1):
        score = hit.get("rerank_score")
        items.append(
            {
                "evidence_id": f"ev_{idx:02d}",
                "chunk_id": hit.get("id"),
                "source_id": hit.get("source_id", "unknown"),
                "title": hit.get("title", "Untitled"),
                "section": hit.get("section"),
                "locator": hit.get("locator"),
                "content_hash": hit.get("content_hash"),
                "url": hit.get("url"),
                "rerank_score": round(float(score), 4) if score is not None else None,
            }
        )
    return items


def run_investigation(
    event: MarketEvent,
    portfolio: Portfolio,
    audit_log: AuditLog | None = None,
    judgment: SeverityJudgment | None = None,
    evidence: list[dict] | None = None,
    *,
    policy: PolicyVersion | None = None,
    price_snapshots: list[Any] | None = None,
    fx_snapshots: list[Any] | None = None,
    allow_fixture_prices: bool = False,
    actor_id: str = "system",
    correlation_id: str | None = None,
) -> RiskReport:
    from packages.core.agents import VERIDICT_CREW

    state_input: dict[str, Any] = {
        "event": event,
        "portfolio": portfolio,
        "affected_tickers": [],
        "evidence": evidence or [],
        "judgment": judgment,
        "policy": policy or DEFAULT_POLICY,
        "drop_fraction": None,
        "expected_loss": Decimal("0.00"),
        "loss_pct_of_portfolio": Decimal("0.0000"),
        "final_report": "",
        "step_count": 0,
        "llm_call_count": 0,
        "fx_snapshots": fx_snapshots or [],
        "allow_fixture_prices": allow_fixture_prices,
    }
    if price_snapshots is not None:
        state_input["price_snapshots"] = price_snapshots

    final_state = VERIDICT_CREW.invoke(state_input)

    resolved_judgment: SeverityJudgment | None = final_state.get("judgment")
    evaluation = final_state.get("policy_evaluation")
    resolution = final_state.get("resolution")
    calc = final_state.get("calculation")
    provenance = _evidence_provenance(final_state.get("evidence") or [])

    report = RiskReport(
        event_id=event.event_id,
        headline=event.headline,
        affected_tickers=final_state.get("affected_tickers") or [],
        drop_fraction=final_state.get("drop_fraction"),
        severity_source=resolved_judgment.source if resolved_judgment else "unknown",
        expected_loss=final_state.get("expected_loss", Decimal("0.00")),
        loss_pct_of_portfolio=final_state.get("loss_pct_of_portfolio", Decimal("0.0000")),
        outcome=evaluation.outcome if evaluation else WorkflowOutcome.ABSTAIN,
        policy_version=evaluation.policy_version if evaluation else DEFAULT_POLICY.version,
        policy_reasons=evaluation.reasons if evaluation else [],
        policy_flags=evaluation.flags if evaluation else [],
        resolution_status=resolution.status.value if resolution else "RESOLVED",
        used_fixture_data=bool(calc.used_fixture_data) if calc else portfolio.is_fixture,
        fallback_used=bool(resolved_judgment.fallback_used) if resolved_judgment else False,
        fallback_reason=resolved_judgment.fallback_reason if resolved_judgment else None,
        model_provider=resolved_judgment.provider if resolved_judgment else "unknown",
        model_id=resolved_judgment.model if resolved_judgment else "unknown",
        prompt_version=resolved_judgment.prompt_version if resolved_judgment else "severity-v1.0",
        schema_version=resolved_judgment.schema_version if resolved_judgment else "1.0",
        request_hash=resolved_judgment.request_hash if resolved_judgment else None,
        response_hash=resolved_judgment.response_hash if resolved_judgment else None,
        evidence_provenance=provenance,
        agent_report=final_state.get("final_report", ""),
    )

    if audit_log is not None:
        audit_log.append(
            {
                "inputs": {
                    "event": event.model_dump(mode="json"),
                    "portfolio": portfolio.model_dump(mode="json"),
                },
                "assumptions": {
                    "drop_fraction": (
                        resolved_judgment.drop_fraction if resolved_judgment else None
                    ),
                    "severity_source": (
                        resolved_judgment.source if resolved_judgment else "unknown"
                    ),
                    "severity_reason": (
                        resolved_judgment.reason if resolved_judgment else None
                    ),
                    "fallback_used": (
                        resolved_judgment.fallback_used if resolved_judgment else False
                    ),
                    "resolver": MAPPING_VERSION,
                    "retriever": "pgvector-hybrid-rrf-crossencoder-v1",
                    "policy_version": report.policy_version,
                    "policy_hash": evaluation.policy_hash if evaluation else None,
                    "evidence": provenance,
                },
                "output": report.model_dump(mode="json"),
                "agent_report": report.agent_report,
            },
            actor_id=actor_id,
            correlation_id=correlation_id,
            event_type="investigation.completed",
        )

    return report
