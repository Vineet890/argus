from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from packages.core.entities import resolve_entities
from packages.core.events import MarketEvent
from packages.core.portfolio import Portfolio, stress_test
from packages.core.retrieve import retrieve_evidence
from packages.core.severity import SeverityJudgment, judge_severity


class InvestigationState(TypedDict):
    event: MarketEvent
    portfolio: Portfolio
    affected_tickers: list[str]
    evidence: list[dict]
    judgment: SeverityJudgment | None
    drop_fraction: float
    expected_loss: float
    loss_pct_of_portfolio: float
    final_report: str


def news_scout(state: InvestigationState) -> dict:
    print("Scout: resolving entities and retrieving evidence...")
    event = state["event"]
    tickers = resolve_entities(event.headline)

    if state["evidence"]:
        return {"affected_tickers": tickers}

    hits: list[dict] = []
    for ticker in tickers:
        found, _, _ = retrieve_evidence(event.headline, ticker=ticker, top_k=2)
        hits.extend(found)

    if not hits:
        hits, _, _ = retrieve_evidence(event.headline, top_k=3)

    return {"affected_tickers": tickers, "evidence": hits}


def quant_agent(state: InvestigationState) -> dict:
    print(f"Quant: judging severity for {state['affected_tickers']}...")
    event = state["event"]
    portfolio = state["portfolio"]

    judgment = state["judgment"]
    if judgment is None:
        texts = [hit["content"] for hit in state["evidence"]]
        judgment = judge_severity(event.headline, evidence=texts)

    result = stress_test(
        portfolio, state["affected_tickers"], drop_fraction=judgment.drop_fraction
    )

    return {
        "judgment": judgment,
        "drop_fraction": judgment.drop_fraction,
        "expected_loss": result.expected_loss,
        "loss_pct_of_portfolio": result.loss_pct_of_portfolio,
    }


def critic_agent(state: InvestigationState) -> dict:
    print("Critic: validating results...")
    drop = state["drop_fraction"]
    loss_pct = state["loss_pct_of_portfolio"]
    judgment = state["judgment"]

    issues = []
    if drop > 0.50:
        issues.append(f"Drop fraction {drop} exceeds 50% threshold")
    if loss_pct > 30.0:
        issues.append(f"Portfolio loss {loss_pct}% exceeds 30% threshold")

    if issues:
        report = f"FLAGGED: {'; '.join(issues)}"
    else:
        report = (
            f"APPROVED: {', '.join(state['affected_tickers'])} expected to drop "
            f"by {drop * 100:.1f}%. Expected loss: ${state['expected_loss']:.2f} "
            f"({loss_pct:.1f}% of portfolio). "
            f"Reason: {judgment.reason if judgment else 'N/A'}"
        )

    return {"final_report": report}


def build_investigation_graph() -> StateGraph:
    graph = StateGraph(InvestigationState)
    graph.add_node("scout", news_scout)
    graph.add_node("quant", quant_agent)
    graph.add_node("critic", critic_agent)

    graph.add_edge(START, "scout")
    graph.add_edge("scout", "quant")
    graph.add_edge("quant", "critic")
    graph.add_edge("critic", END)

    return graph.compile()


ARGUS_CREW = build_investigation_graph()