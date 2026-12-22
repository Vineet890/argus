"""Deterministic, versioned risk-policy evaluator.

Never returns APPROVED automatically; only an authenticated human approver can
transition a workflow outcome to APPROVED or REJECTED.
"""

from __future__ import annotations

from decimal import Decimal

from packages.core.contracts import (
    CalculationRun,
    PolicyEvaluation,
    PolicyVersion,
    ResolutionStatus,
    WorkflowOutcome,
)

DEFAULT_POLICY = PolicyVersion(version="risk-policy-v1.0")


def evaluate_policy(
    *,
    policy: PolicyVersion = DEFAULT_POLICY,
    resolution_status: ResolutionStatus = ResolutionStatus.RESOLVED,
    drop_fraction: Decimal | float | None = None,
    loss_pct_of_portfolio: Decimal | float = Decimal("0"),
    evidence_count: int = 0,
    invalid_citations: list[int | str] | None = None,
    model_abstained: bool = False,
    model_abstain_reason: str | None = None,
    fallback_used: bool = False,
    fallback_reason: str | None = None,
    calculation: CalculationRun | None = None,
    retrieval_failed: bool = False,
    source_conflict: bool = False,
    injection_suspected: bool = False,
) -> PolicyEvaluation:
    reasons: list[str] = []
    flags: list[str] = []

    if injection_suspected:
        reasons.append("Injection-suspect text detected; abstaining per policy.")
        flags.append("INJECTION_SUSPECTED")
        return PolicyEvaluation(
            outcome=WorkflowOutcome.ABSTAIN,
            policy_version=policy.version,
            policy_hash=policy.content_hash(),
            reasons=reasons,
            flags=flags,
            requires_human_review=True,
        )

    if retrieval_failed:
        reasons.append("Evidence retrieval failed; failing closed.")
        flags.append("RETRIEVAL_FAILED")
        return PolicyEvaluation(
            outcome=WorkflowOutcome.ABSTAIN,
            policy_version=policy.version,
            policy_hash=policy.content_hash(),
            reasons=reasons,
            flags=flags,
            requires_human_review=True,
        )

    if resolution_status == ResolutionStatus.UNRESOLVED:
        reasons.append("No issuer/entity could be deterministically resolved.")
        flags.append("ENTITY_UNRESOLVED")
        return PolicyEvaluation(
            outcome=WorkflowOutcome.ABSTAIN,
            policy_version=policy.version,
            policy_hash=policy.content_hash(),
            reasons=reasons,
            flags=flags,
            requires_human_review=True,
        )

    if invalid_citations:
        reasons.append(f"Rejected fabricated or unknown citations: {invalid_citations}")
        flags.append("INVALID_CITATIONS")
        return PolicyEvaluation(
            outcome=WorkflowOutcome.ABSTAIN,
            policy_version=policy.version,
            policy_hash=policy.content_hash(),
            reasons=reasons,
            flags=flags,
            requires_human_review=True,
        )

    if model_abstained:
        reasons.append(
            f"Model abstained: {model_abstain_reason or 'insufficient evidence'}"
        )
        flags.append("MODEL_ABSTAIN")
        return PolicyEvaluation(
            outcome=WorkflowOutcome.ABSTAIN,
            policy_version=policy.version,
            policy_hash=policy.content_hash(),
            reasons=reasons,
            flags=flags,
            requires_human_review=True,
        )

    if drop_fraction is None:
        reasons.append("No validated impact_fraction available for consequence math.")
        flags.append("MISSING_IMPACT")
        return PolicyEvaluation(
            outcome=WorkflowOutcome.ABSTAIN,
            policy_version=policy.version,
            policy_hash=policy.content_hash(),
            reasons=reasons,
            flags=flags,
            requires_human_review=True,
        )

    if calculation is not None and calculation.data_issues:
        reasons.extend(calculation.data_issues)
        flags.append("DATA_QUALITY_ISSUE")
        if calculation.used_stale_data:
            flags.append("STALE_DATA")
        return PolicyEvaluation(
            outcome=WorkflowOutcome.ABSTAIN,
            policy_version=policy.version,
            policy_hash=policy.content_hash(),
            reasons=reasons,
            flags=flags,
            requires_human_review=True,
        )

    drop = Decimal(str(drop_fraction))
    loss_pct = Decimal(str(loss_pct_of_portfolio))
    review = False

    if resolution_status == ResolutionStatus.AMBIGUOUS and policy.require_human_approval_on_ambiguity:
        review = True
        reasons.append("Entity resolution is AMBIGUOUS; human review required.")
        flags.append("ENTITY_AMBIGUOUS")

    if fallback_used:
        flags.append("PROVIDER_FALLBACK")
        if policy.require_human_approval_on_fallback:
            review = True
            reasons.append(
                f"Fallback model/path used ({fallback_reason or 'unspecified'}); review required."
            )

    if policy.require_citations_for_no_escalation and evidence_count == 0:
        review = True
        reasons.append("No primary-source evidence available; review required.")
        flags.append("MISSING_EVIDENCE")

    if source_conflict:
        review = True
        reasons.append("Conflicting source evidence detected; review required.")
        flags.append("SOURCE_CONFLICT")

    if calculation is not None and calculation.used_fixture_data:
        flags.append("FIXTURE_DATA")
        if policy.require_human_approval_on_fixture:
            review = True
            reasons.append("Calculation uses fixture data; review required.")

    if drop > policy.high_drop_threshold:
        review = True
        reasons.append(
            f"Impact fraction {drop} exceeds high threshold {policy.high_drop_threshold}."
        )
        flags.append("HIGH_IMPACT")
    elif drop > policy.review_drop_threshold:
        review = True
        reasons.append(
            f"Impact fraction {drop} exceeds review threshold {policy.review_drop_threshold}."
        )
        flags.append("ELEVATED_IMPACT")

    if loss_pct > policy.high_loss_pct_threshold:
        review = True
        reasons.append(
            f"Portfolio loss {loss_pct}% exceeds high threshold {policy.high_loss_pct_threshold}%."
        )
        flags.append("HIGH_PORTFOLIO_LOSS")
    elif loss_pct > policy.review_loss_pct_threshold:
        review = True
        reasons.append(
            f"Portfolio loss {loss_pct}% exceeds review threshold {policy.review_loss_pct_threshold}%."
        )
        flags.append("ELEVATED_PORTFOLIO_LOSS")

    outcome = WorkflowOutcome.REVIEW_REQUIRED if review else WorkflowOutcome.NO_ESCALATION
    return PolicyEvaluation(
        outcome=outcome,
        policy_version=policy.version,
        policy_hash=policy.content_hash(),
        reasons=reasons,
        flags=flags,
        requires_human_review=review,
    )
