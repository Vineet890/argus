"""Bounded hybrid retrieval + cross-encoder reranking + context assembly."""

from __future__ import annotations

from packages.core.config import get_settings
from packages.core.context import Citation, assemble_context
from packages.core.reranker import rerank
from packages.db.search import hybrid_search


def retrieve_evidence(
    query: str,
    ticker: str | None = None,
    candidates: int | None = None,
    top_k: int | None = None,
) -> tuple[list[dict], str, list[Citation]]:
    cfg = get_settings()
    bounded_candidates = min(candidates or cfg.retrieval_candidates, 50)
    bounded_top_k = min(top_k or cfg.retrieval_top_k, 10)
    hits = hybrid_search(query, top_k=bounded_candidates, ticker=ticker)
    reranked = rerank(query, hits, top_k=bounded_top_k)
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
        print(f"  [{citation.label}] ({citation.evidence_id}) {citation.title} / {citation.section}")
    print("\nCONTEXT BLOCK:\n", block[:400])
