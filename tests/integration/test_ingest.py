from pathlib import Path

import pytest

from packages.core.embeddings import MODEL_NAME
from packages.core.ingest import ingest_file
from packages.db.repository import delete_document, stats

FIXTURE = Path("data/documents/aapl_risk_factors.txt")
TEST_SOURCE_ID = "test:aapl-risk"


@pytest.fixture
def clean_document():
    delete_document(TEST_SOURCE_ID)
    yield
    delete_document(TEST_SOURCE_ID)


@pytest.mark.integration
def test_ingest_then_skip_unchanged(clean_document):
    first = ingest_file(FIXTURE, TEST_SOURCE_ID, "Test Doc", "fixture", {"ticker": "AAPL"})
    assert first["status"] == "ingested"
    assert first["chunks_written"] > 0

    second = ingest_file(FIXTURE, TEST_SOURCE_ID, "Test Doc", "fixture", {"ticker": "AAPL"})
    assert second["status"] == "unchanged"
    assert second["chunks_written"] == 0


@pytest.mark.integration
def test_chunks_record_embedding_model(clean_document):
    ingest_file(FIXTURE, TEST_SOURCE_ID, "Test Doc", "fixture", {"ticker": "AAPL"})
    snapshot = stats()
    assert snapshot["chunks"] > 0
    assert MODEL_NAME in snapshot["models"]


@pytest.mark.integration
def test_delete_cascades_to_chunks(clean_document):
    ingest_file(FIXTURE, TEST_SOURCE_ID, "Test Doc", "fixture", {"ticker": "AAPL"})
    before = stats()["chunks"]
    assert delete_document(TEST_SOURCE_ID) is True
    assert stats()["chunks"] < before