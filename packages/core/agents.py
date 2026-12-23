"""Bounded LangGraph investigation workflow (Scout -> Quant -> Critic).

Security invariants:
- Scout only reads entity mappings and evidence retrieval (never modifies state).
- Quant sends ONLY untrusted event + evidence text to the LLM (never portfolio data).
- All financial math runs in deterministic Decimal Python code.
- Critic evaluates deterministic versioned policy and NEVER emits APPROVED
  automatically; APPROVED requires an authenticated human Approver action.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from packages.core.config import DEMO_DISCLAIMER, get_settings
from packages.core.context import assemble_context
from packages.core.contracts import (
    CalculationRun,
    PolicyEvaluation,
    PolicyVersion,
    ResolutionStatus,
    WorkflowOutcome,
)
from packages.core.entities import EntityResolutionResult, resolve_entities_detailed
from packages.core.events import MarketEvent
from packages.core.policy import DEFAULT_POLICY, evaluate_policy
from packages.core.portfolio import Portfolio, compute_consequence, stress_test
from packages.core.retrieve import retrieve_evidence
from packages.core.severity import SeverityJudgment, judge_severity
from packages.core import tracing
from packages.core.injection import detect_instruction_override

GRAPH_VERSION = "veridict-graph-v2"


class InvestigationState(TypedDict, total=False):
    event: MarketEvent
    portfolio: Portfolio
    affected_tickers: list[str]
    resolution: EntityResolutionResult | None
    evidence: list[dict]
    context_block: str
    citations: list[Any]
    retrieval_failed: bool
    judgment: SeverityJudgment | None
    calculation: CalculationRun | None
    policy: PolicyVersion | None
    policy_evaluation: PolicyEvaluation | None
    outcome: WorkflowOutcome
    drop_fraction: float | None
    expected_loss: Decimal
    loss_pct_of_portfolio: Decimal
    final_report: str
    step_count: int
    llm_call_count: int
    price_snapshots: list[Any]
    fx_snapshots: list[Any]
    allow_fixture_prices: bool


def _check_step_budget(state: InvestigationState) -> int:
    limit = get_settings().max_graph_steps
    current = int(state.get("step_count", 0)) + 1
    if current > limit:
        raise RuntimeError(f"Graph step budget ({limit}) exceeded")
    return current


def news_scout(state: InvestigationState) -> dict:
    with tracing.node_span("scout"):
        return _news_scout_impl(state)


def _news_scout_impl(state: InvestigationState) -> dict:
    step = _check_step_budget(state)
    event = state["event"]
    resolution = resolve_entities_detailed(event.headline)
    tickers = resolution.tickers

    existing_evidence = state.get("evidence") or []
    if existing_evidence:
        normalized = [
            {
                "id": hit.get("id", idx),
                "source_id": hit.get("source_id", "unknown"),
                "title": hit.get("title", "Untitled"),
                "section": hit.get("section"),
                "locator": hit.get("locator"),
                "content": hit.get("content", ""),
                "content_hash": hit.get("content_hash"),
                "url": hit.get("url"),
                "rerank_score": hit.get("rerank_score"),
            }
            for idx, hit in enumerate(existing_evidence, start=1)
        ]
        block, citations = assemble_context(normalized)
        return {
            "affected_tickers": tickers,
            "resolution": resolution,
            "context_block": block,
            "citations": citations,
            "retrieval_failed": False,
            "step_count": step,
        }

    # Fail closed if retrieval errors out (never invent evidence).
    try:
        hits: list[dict] = []
        seen_hashes: set[str] = set()
        for ticker in tickers:
            found, _, _ = retrieve_evidence(event.headline, ticker=ticker, top_k=2)
            for hit in found:
                fp = hit.get("content_hash") or str(hit.get("id"))
                if fp not in seen_hashes:
                    seen_hashes.add(fp)
                    hits.append(hit)

        if not hits and resolution.status != ResolutionStatus.UNRESOLVED:
            found, _, _ = retrieve_evidence(event.headline, top_k=3)
            hits.extend(found)

        block, citations = assemble_context(hits)
        return {
            "affected_tickers": tickers,
            "resolution": resolution,
            "evidence": hits,
            "context_block": block,
            "citations": citations,
            "retrieval_failed": False,
            "step_count": step,
        }
    except (OSError, RuntimeError, ValueError, KeyError, TimeoutError):
        return {
            "affected_tickers": tickers,
            "resolution": resolution,
            "evidence": [],
            "context_block": "",
            "citations": [],
            "retrieval_failed": True,
            "step_count": step,
        }


def quant_agent(state: InvestigationState) -> dict:
    with tracing.node_span("quant"):
        return _quant_agent_impl(state)


def _quant_agent_impl(state: InvestigationState) -> dict:
    step = _check_step_budget(state)
    event = state["event"]
    portfolio = state["portfolio"]
    affected = state.get("affected_tickers") or []
    llm_calls = int(state.get("llm_call_count", 0))

    judgment = state.get("judgment")
    if judgment is None:
        # Deterministic injection screen: untrusted headline + evidence text.
        # Runs in application code, never in the prompt.
        evidence_texts = [
            str(hit.get("content", "")) for hit in (state.get("evidence") or [])
        ]
        if detect_instruction_override(event.headline, evidence_texts):
            judgment = SeverityJudgment(
                drop_fraction=None,
                reason="Injection-suspect text detected; abstaining per policy",
                source="abstain:injection",
                abstain=True,
                abstain_reason="injection_suspected",
                injection_suspected=True,
            )
        else:
            max_llm = get_settings().max_llm_calls
            if llm_calls >= max_llm:
                judgment = SeverityJudgment(
                    drop_fraction=None,
                    reason=f"LLM call budget ({max_llm}) exceeded",
                    source="abstain:budget-exceeded",
                    abstain=True,
                    abstain_reason=f"LLM call budget ({max_llm}) exceeded",
                    fallback_used=True,
                    fallback_reason="BudgetExceeded",
                )
            else:
                llm_calls += 1
                citations = state.get("citations") or []
                allowed_ids = {c.evidence_id for c in citations}
                context_block = state.get("context_block")
                if context_block is not None and citations:
                    judgment = judge_severity(
                        event.headline,
                        context_block=context_block,
                        allowed_evidence_ids=allowed_ids,
                    )
                else:
                    texts = [
                        hit.get("content", "")
                        for hit in (state.get("evidence") or [])
                    ]
                    judgment = judge_severity(event.headline, evidence=texts)

    price_snaps = state.get("price_snapshots")
    fx_snaps = state.get("fx_snapshots") or []

    if price_snaps is not None:
        snapshot = portfolio.to_snapshot(as_of=event.timestamp)
        calc = compute_consequence(
            portfolio_snapshot=snapshot,
            affected_tickers=affected,
            impact_fraction=judgment.drop_fraction,
            as_of=event.timestamp,
            price_snapshots=price_snaps,
            fx_snapshots=fx_snaps,
            allow_fixture_prices=bool(state.get("allow_fixture_prices", False)),
        )
        expected_loss = calc.expected_loss
        loss_pct = calc.loss_pct_of_portfolio
    elif judgment.drop_fraction is not None and not judgment.abstain:
        result = stress_test(portfolio, affected, drop_fraction=judgment.drop_fraction)
        expected_loss = result.expected_loss
        loss_pct = result.loss_pct_of_portfolio
        calc = CalculationRun(
            base_currency=portfolio.base_currency,
            portfolio_snapshot_id=None,
            impact_fraction=Decimal(str(judgment.drop_fraction)),
            total_portfolio_value=portfolio.total_value,
            affected_value=result.affected_value,
            expected_loss=result.expected_loss,
            loss_pct_of_portfolio=result.loss_pct_of_portfolio,
            intermediates={"mode": "inline_portfolio_fixture"},
            used_fixture_data=portfolio.is_fixture,
        )
    else:
        expected_loss = Decimal("0.00")
        loss_pct = Decimal("0.0000")
        calc = CalculationRun(
            base_currency=portfolio.base_currency,
            total_portfolio_value=portfolio.total_value,
            data_issues=[judgment.abstain_reason or "Missing validated impact_fraction."],
            used_fixture_data=portfolio.is_fixture,
        )

    return {
        "judgment": judgment,
        "calculation": calc,
        "drop_fraction": judgment.drop_fraction,
        "expected_loss": expected_loss,
        "loss_pct_of_portfolio": loss_pct,
        "llm_call_count": llm_calls,
        "step_count": step,
    }


def critic_agent(state: InvestigationState) -> dict:
    with tracing.node_span("critic"):
        return _critic_agent_impl(state)


def _critic_agent_impl(state: InvestigationState) -> dict:
    step = _check_step_budget(state)
    policy = state.get("policy") or DEFAULT_POLICY
    judgment = state.get("judgment")
    resolution = state.get("resolution")
    calc = state.get("calculation")
    evidence = state.get("evidence") or []

    evaluation = evaluate_policy(
        policy=policy,
        resolution_status=(
            resolution.status if resolution is not None else ResolutionStatus.RESOLVED
        ),
        drop_fraction=state.get("drop_fraction"),
        loss_pct_of_portfolio=state.get("loss_pct_of_portfolio", Decimal("0.0000")),
        evidence_count=len(evidence),
        invalid_citations=judgment.invalid_citations if judgment else [],
        model_abstained=bool(judgment.abstain) if judgment else True,
        model_abstain_reason=judgment.abstain_reason if judgment else "missing judgment",
        fallback_used=bool(judgment.fallback_used) if judgment else False,
        fallback_reason=judgment.fallback_reason if judgment else None,
        injection_suspected=bool(judgment.injection_suspected) if judgment else False,
        calculation=calc,
        retrieval_failed=bool(state.get("retrieval_failed", False)),
    )

    tickers = ", ".join(state.get("affected_tickers") or []) or "none"
    drop = state.get("drop_fraction")
    loss = state.get("expected_loss", Decimal("0.00"))
    loss_pct = state.get("loss_pct_of_portfolio", Decimal("0.0000"))

    if evaluation.outcome == WorkflowOutcome.NO_ESCALATION:
        drop_pct_str = f"{drop * 100:.1f}%" if drop is not None else "N/A"
        report = (
            f"NO_ESCALATION: {tickers} estimated impact {drop_pct_str}. "
            f"Expected loss: ${loss:.2f} ({loss_pct:.2f}% of portfolio). "
            f"Policy: {evaluation.policy_version}. "
            f"Reason: {judgment.reason if judgment else 'N/A'}. "
            f"{DEMO_DISCLAIMER}"
        )
    else:
        reason_text = "; ".join(evaluation.reasons) or "Policy gate triggered"
        report = (
            f"{evaluation.outcome.value}: {reason_text}. "
            f"Tickers: {tickers}. Policy: {evaluation.policy_version}. "
            f"{DEMO_DISCLAIMER}"
        )

    return {
        "policy_evaluation": evaluation,
        "outcome": evaluation.outcome,
        "final_report": report,
        "step_count": step,
    }


def build_investigation_graph(checkpointer: Any | None = None) -> Any:
    graph = StateGraph(InvestigationState)
    graph.add_node("scout", news_scout)
    graph.add_node("quant", quant_agent)
    graph.add_node("critic", critic_agent)

    graph.add_edge(START, "scout")
    graph.add_edge("scout", "quant")
    graph.add_edge("quant", "critic")
    graph.add_edge("critic", END)

    return graph.compile(checkpointer=checkpointer)


VERIDICT_CREW = build_investigation_graph()
