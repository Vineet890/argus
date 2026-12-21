import pytest

from packages.core.retrieval import VectorStore, chunk_text


def test_chunk_text_basic():
    text = "A" * 1000
    chunks = chunk_text(text, chunk_size=400, overlap=50)
    assert len(chunks) > 2
    assert all(len(c) <= 400 for c in chunks)


@pytest.mark.integration
def test_vector_store_search():
    store = VectorStore()
    store.add(
        "Apple faces new supply chain sanctions from foreign governments.",
        metadata={"source": "news"},
    )
    store.add(
        "Tesla releases a new electric vehicle with improved range.",
        metadata={"source": "news"},
    )
    store.add(
        "Federal Reserve raises interest rates by 50 basis points.",
        metadata={"source": "macro"},
    )
    results = store.search("trade embargoes disrupt logistics", top_k=2)
    assert len(results) == 2
    assert results[0]["score"] > results[1]["score"]
    assert "sanctions" in results[0]["text"]
