import pytest

from packages.db.search import hybrid_search, lexical_search, vector_search


@pytest.mark.integration
def test_vector_search_returns_ranked_scored_hits():
    hits = vector_search("trade restrictions and supply chain disruption", limit=5)
    assert hits
    scores = [hit["score"] for hit in hits]
    assert scores == sorted(scores, reverse=True)
    assert all(-1.0 <= score <= 1.0 for score in scores)
    assert all({"id", "content", "section", "source_id"} <= set(hit) for hit in hits)


@pytest.mark.integration
def test_lexical_search_finds_a_term_from_the_corpus():
    seed = vector_search("supply chain suppliers", limit=1)
    assert seed

    words = [w.strip(".,;:()").lower() for w in seed[0]["content"].split()]
    candidates = [w for w in words if len(w) >= 6 and w.isalpha()]
    assert candidates

    hits = lexical_search(candidates[0], limit=5)
    assert hits


@pytest.mark.integration
def test_metadata_filter_returns_only_requested_ticker():
    hits = hybrid_search("supply chain risk", ticker="TSLA", top_k=5)
    assert hits
    assert all(hit["metadata"]["ticker"] == "TSLA" for hit in hits)


@pytest.mark.integration
def test_fixtures_never_serve_retrieval():
    hits = hybrid_search("supply chain sanctions", top_k=5)
    assert hits
    assert all(hit["source_id"].startswith("sec:") for hit in hits)


@pytest.mark.integration
def test_hybrid_scores_are_ordered():
    hits = hybrid_search("manufacturing concentration risk", top_k=3)
    assert hits
    scores = [hit["rrf_score"] for hit in hits]
    assert scores == sorted(scores, reverse=True)


@pytest.mark.integration
def test_no_duplicate_content_in_results():
    hits = hybrid_search("supply chain", top_k=5)
    hashes = [hit["content_hash"] for hit in hits]
    assert len(hashes) == len(set(hashes))