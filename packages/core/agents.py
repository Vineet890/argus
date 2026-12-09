from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from packages.core.events import MarketEvent
from packages.core.investigation import RiskReport, resolve_entities
from packages.core.knowledge import get_evidence
from packages.core.portfolio import Portfolio, stress_test
from packages.core.severity import SeverityJudgment, judge_severity


class InvestigationState(TypedDict):
    event: MarketEvent
    portfolio: Portfolio
    affected_tickers: list[str]
    evidence: list[str]
    judgment: SeverityJudgment | None
    drop_fraction: float
    expected_loss: float
    loss_pct_of_portfolio: float
    final_report: str


def news_scout(state: InvestigationState) -> dict:
    print("Scout: Resolving entities and retrieving RAG evidence...")
    event = state["event"]
    
    tickers = resolve_entities(event.headline)
    evidence = get_evidence(event.headline, top_k=2)
    
    return {
        "affected_tickers": tickers,
        "evidence": evidence,
    }


def quant_agent(state: InvestigationState) -> dict:
    print(f"Quant: Judging severity and calculating risk for {state['affected_tickers']}...")
    event = state["event"]
    portfolio = state["portfolio"]
    tickers = state["affected_tickers"]
    evidence = state["evidence"]

    # If a judgment was pre-seeded (e.g. by a test), use it. Otherwise ask the LLM.
    judgment = state["judgment"]
    if judgment is None:
        judgment = judge_severity(event.headline, evidence=evidence)

    result = stress_test(portfolio, tickers, drop_fraction=judgment.drop_fraction)

    return {
        "judgment": judgment,
        "drop_fraction": judgment.drop_fraction,
        "expected_loss": result.expected_loss,
        "loss_pct_of_portfolio": result.loss_pct_of_portfolio,
    }


def critic_agent(state: InvestigationState) -> dict:
    print(f"Critic: Validating results and assembling report...")
    event = state["event"]
    tickers = state["affected_tickers"]
    drop = state["drop_fraction"]
    expected_loss = state["expected_loss"]
    loss_pct = state["loss_pct_of_portfolio"]
    judgment = state["judgment"]
    
    # Sanity checks
    issues = []
    if drop > 0.50:
        issues.append(f"Drop fraction {drop} exceeds 50% threshold")
    if loss_pct > 30.0:
        issues.append(f"Portfolio loss {loss_pct}% exceeds 30% threshold")
    
    if issues:
        report = f"FLAGGED: {'; '.join(issues)}"
    else:
        report = (
            f"APPROVED: {', '.join(tickers)} expected to drop by {drop*100:.1f}%. "
            f"Expected loss: ${expected_loss:.2f} ({loss_pct:.1f}% of portfolio). "
            f"Reason: {judgment.reason if judgment else 'N/A'}"
        )
    
    return {"final_report": report}


def build_investigation_graph() -> StateGraph:
    graph = StateGraph(InvestigationState)
    
    # Add the runners
    graph.add_node("scout", news_scout)
    graph.add_node("quant", quant_agent)
    graph.add_node("critic", critic_agent)
    
    # Draw the track
    graph.add_edge(START, "scout")
    graph.add_edge("scout", "quant")
    graph.add_edge("quant", "critic")
    graph.add_edge("critic", END)
    
    return graph.compile()


# Create the single, compiled application
ARGUS_CREW = build_investigation_graph()