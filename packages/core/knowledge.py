"""DEPRECATED: in-memory prototype. Superseded by packages/db/search.py.
Retained only until evals.py is re-baselined against the real corpus."""
from packages.core.retrieval import VectorStore


def build_knowledge_base() -> VectorStore:
    store = VectorStore()
    
    # Fake SEC Filing 10-K for Apple
    store.add(
        "Apple Inc. relies on a complex global supply chain. Disruptions in foreign trade, "
        "sanctions, or embargoes affecting key suppliers in Asia could severely impact our "
        "ability to manufacture iPhones, leading to projected revenue drops of 15% to 25%.",
        metadata={"source": "AAPL-10K-2025"},
    )
    
    # Fake Earnings Report for Tesla
    store.add(
        "Tesla's Gigafactory in Texas has optimized its battery production line. New logistics "
        "routing has decreased shipping costs, improving overall profit margins by 4%.",
        metadata={"source": "TSLA-Q3-Earnings"},
    )
    
    # Fake Macro Fed Data
    store.add(
        "The Federal Reserve's 50 basis point rate hike increases borrowing costs across the "
        "equities market. Historically, high-growth tech stocks experience a 5% to 10% "
        "valuation compression following such macroeconomic shocks.",
        metadata={"source": "FED-Minutes-Oct"},
    )
    
    return store


_GLOBAL_STORE: VectorStore | None = None


def search_evidence(query: str, top_k: int = 2) -> list[dict]:
    global _GLOBAL_STORE
    if _GLOBAL_STORE is None:
        _GLOBAL_STORE = build_knowledge_base()
    return _GLOBAL_STORE.search(query, top_k=top_k)


def get_evidence(query: str, top_k: int = 2) -> list[str]:
    return [r["text"] for r in search_evidence(query, top_k=top_k)]