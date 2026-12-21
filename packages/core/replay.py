"""Historical decision replay: exact replay vs. separate re-evaluation."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from packages.core.contracts import (
    PolicyVersion,
    ReplayRun,
    ResolutionStatus,
    WorkflowOutcome,
)
from packages.core.policy import DEFAULT_POLICY, evaluate_policy
from packages.core.portfolio import Portfolio, stress_test


def exact_replay(
    record: dict[str, Any],
    *,
    policy: PolicyVersion | None = None,
) -> ReplayRun:
    """Reconstruct the historical deterministic calculation from captured inputs.

    Never mutates or overwrites the original investigation record, and never calls
    an external LLM or network resource.
    """
    inv_id = record["investigation_id"]
    orig_outcome = WorkflowOutcome(record["outcome"])
    orig_loss = (
        Decimal(str(record["expected_loss"]))
        if record.get("expected_loss") is not None
        else None
    )
    active_policy = policy or PolicyVersion.model_validate(
        record.get("policy_config") or DEFAULT_POLICY.model_dump(mode="json")
    )
    portfolio = Portfolio.model_validate(record["portfolio"])
    tickers: list[str] = list(record.get("affected_tickers") or [])
    drop_raw = record.get("drop_fraction")
    model_abstained = bool(record.get("model_abstained", False))
    fallback_used = bool(record.get("fallback_used", False))
    resolution_status = ResolutionStatus(record.get("resolution_status", "RESOLVED"))
    evidence_count = len(record.get("evidence") or [])

    if drop_raw is not None and not model_abstained:
        stress = stress_test(portfolio, tickers, drop_fraction=drop_raw)
        replay_loss = stress.expected_loss
        loss_pct = stress.loss_pct_of_portfolio
    else:
        replay_loss = Decimal("0.00")
        loss_pct = Decimal("0.0000")

    evaluation = evaluate_policy(
        policy=active_policy,
        resolution_status=resolution_status,
        drop_fraction=drop_raw,
        loss_pct_of_portfolio=loss_pct,
        evidence_count=evidence_count,
        model_abstained=model_abstained,
        fallback_used=fallback_used,
    )

    # Note: human approval transitions are separate append-only records; compare
    # against the pre-approval machine outcome when present.
    baseline_outcome = WorkflowOutcome(
        record.get("machine_outcome", record["outcome"])
    )
    diffs: list[str] = []
    if evaluation.outcome != baseline_outcome:
        diffs.append(
            f"outcome mismatch: original={baseline_outcome.value}, replay={evaluation.outcome.value}"
        )
    if orig_loss is not None and replay_loss != orig_loss:
        diffs.append(
            f"expected_loss mismatch: original={orig_loss}, replay={replay_loss}"
        )

    return ReplayRun(
        original_investigation_id=inv_id,
        mode="exact",
        exact_match=len(diffs) == 0,
        policy_version=active_policy.version,
        model_id=record.get("model_id"),
        prompt_version=record.get("prompt_version"),
        original_outcome=orig_outcome,
        replay_outcome=evaluation.outcome,
        original_expected_loss=orig_loss,
        replay_expected_loss=replay_loss,
        diffs=diffs,
    )


def re_evaluate(
    record: dict[str, Any],
    *,
    policy: PolicyVersion,
    new_drop_fraction: float | None = None,
    new_evidence: list[dict[str, Any]] | None = None,
    model_id: str | None = None,
    prompt_version: str | None = None,
) -> ReplayRun:
    """Run updated policy/evidence/model settings against historical inputs.

    Produces a distinct ReplayRun labeled mode='re_evaluate' without altering
    the original historical decision.
    """
    inv_id = record["investigation_id"]
    orig_outcome = WorkflowOutcome(record["outcome"])
    orig_loss = (
        Decimal(str(record["expected_loss"]))
        if record.get("expected_loss") is not None
        else None
    )
    portfolio = Portfolio.model_validate(record["portfolio"])
    tickers: list[str] = list(record.get("affected_tickers") or [])
    drop_raw = record.get("drop_fraction") if new_drop_fraction is None else new_drop_fraction
    evidence_list = (
        list(record.get("evidence") or []) if new_evidence is None else new_evidence
    )
    model_abstained = drop_raw is None

    if drop_raw is not None:
        stress = stress_test(portfolio, tickers, drop_fraction=drop_raw)
        replay_loss = stress.expected_loss
        loss_pct = stress.loss_pct_of_portfolio
    else:
        replay_loss = Decimal("0.00")
        loss_pct = Decimal("0.0000")

    evaluation = evaluate_policy(
        policy=policy,
        resolution_status=ResolutionStatus(record.get("resolution_status", "RESOLVED")),
        drop_fraction=drop_raw,
        loss_pct_of_portfolio=loss_pct,
        evidence_count=len(evidence_list),
        model_abstained=model_abstained,
        fallback_used=bool(record.get("fallback_used", False)),
    )

    diffs: list[str] = []
    if evaluation.outcome != orig_outcome:
        diffs.append(
            f"outcome changed: original={orig_outcome.value}, new={evaluation.outcome.value}"
        )
    if orig_loss is not None and replay_loss != orig_loss:
        diffs.append(
            f"expected_loss changed: original={orig_loss}, new={replay_loss}"
        )

    return ReplayRun(
        original_investigation_id=inv_id,
        mode="re_evaluate",
        exact_match=len(diffs) == 0,
        policy_version=policy.version,
        model_id=model_id or record.get("model_id"),
        prompt_version=prompt_version or record.get("prompt_version"),
        original_outcome=orig_outcome,
        replay_outcome=evaluation.outcome,
        original_expected_loss=orig_loss,
        replay_expected_loss=replay_loss,
        diffs=diffs,
    )
