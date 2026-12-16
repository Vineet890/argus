import pytest

from packages.db.search import hybrid_search, lexical_search, vector_search


@pytest.mark.integration
def test_vector_search_matches_meaning():
    hits = vector_search("trade embargoes disrupt logistics", limit=1)
    assert hits
    assert "sanctions" in hits[0]["content"].lower()


@pytest.mark.integration
def test_lexical_search_matches_exact_word():
    hits = lexical_search("embargoes", limit=3)
    assert hits
    assert any("embargoes" in h["content"].lower() for h in hits)


@pytest.mark.integration
def test_hybrid_returns_ranked_results():
    hits = hybrid_search("supply chain sanctions risk", top_k=3)
    assert hits
    assert hits[0]["rrf_score"] >= hits[-1]["rrf_score"]


@pytest.mark.integration
def test_metadata_filter_excludes_other_tickers():
    assert hybrid_search("supply chain", ticker="AAPL")
    assert hybrid_search("supply chain", ticker="TSLA") == []