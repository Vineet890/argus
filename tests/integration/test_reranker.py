import pytest

from packages.core.reranker import rerank
from packages.db.search import hybrid_search


@pytest.mark.integration
def test_rerank_scores_and_orders():
    hits = hybrid_search("supply chain sanctions", top_k=5)
    reranked = rerank("supply chain sanctions", hits, top_k=2)

    assert len(reranked) == 2
    assert reranked[0]["rerank_score"] >= reranked[1]["rerank_score"]


@pytest.mark.integration
def test_rerank_handles_empty():
    assert rerank("anything", [], top_k=3) == []