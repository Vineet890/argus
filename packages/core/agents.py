from typing import TypedDict

from langgraph.graph import END, START, StateGraph


class InvestigationState(TypedDict):
    headline: str
    affected_tickers: list[str]
    drop_fraction: float
    final_report: str


def news_scout(state: InvestigationState) -> dict:
    print("Scout: Reading headline and searching knowledge base...")
    headline = state["headline"]
    
    # Mock entity resolution / RAG retrieval
    if "apple" in headline.lower():
        tickers = ["AAPL"]
    else:
        tickers = ["UNKNOWN"]
        
    return {"affected_tickers": tickers}


def quant_agent(state: InvestigationState) -> dict:
    print(f"Quant: Calculating risk for {state['affected_tickers']}...")
    tickers = state["affected_tickers"]
    
    # Mock severity judgment
    if "AAPL" in tickers:
        drop = 0.05
    else:
        drop = 0.0
        
    return {"drop_fraction": drop}


def critic_agent(state: InvestigationState) -> dict:
    print(f"Critic: Verifying drop fraction {state['drop_fraction']}...")
    drop = state["drop_fraction"]
    tickers = state["affected_tickers"]
    
    if drop > 0.20:
        report = "REJECTED: Drop fraction too high, hallucination suspected."
    else:
        report = f"APPROVED: {tickers} expected to drop by {drop*100}%."
        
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