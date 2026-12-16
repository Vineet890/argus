from packages.core.context import assemble_context
from packages.core.reranker import rerank
from packages.db.search import hybrid_search


def retrieve_evidence(
    query: str,
    ticker: str | None = None,
    candidates: int = 20,
    top_k: int = 3,
) -> tuple[list[dict], str, list]:
    hits = hybrid_search(query, top_k=candidates, ticker=ticker)
    reranked = rerank(query, hits, top_k=top_k)
    block, citations = assemble_context(reranked)
    return reranked, block, citations


if __name__ == "__main__":
    query = "What is the exposure to foreign trade sanctions?"
    hits, block, citations = retrieve_evidence(query)

    print("RERANKED:")
    for hit in hits:
        print(f"  {hit['rerank_score']:+.3f}  {hit['section']}")
    print("\nCITATIONS:")
    for citation in citations:
        print(f"  [{citation.label}] {citation.title} / {citation.section}")
    print("\nCONTEXT BLOCK:\n", block[:400])