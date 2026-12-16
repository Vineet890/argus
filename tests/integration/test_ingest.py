from pathlib import Path

import pytest

from packages.core.embeddings import MODEL_NAME
from packages.core.ingest import ingest_file
from packages.db.repository import stats

FIXTURE = Path("data/documents/aapl_risk_factors.txt")


@pytest.mark.integration
def test_ingest_then_skip_unchanged():
    first = ingest_file(
        FIXTURE, "test:aapl-risk", "Test Doc", "fixture", {"ticker": "AAPL"}
    )
    assert first["status"] == "ingested"
    assert first["chunks_written"] > 0

    second = ingest_file(
        FIXTURE, "test:aapl-risk", "Test Doc", "fixture", {"ticker": "AAPL"}
    )
    assert second["status"] == "unchanged"
    assert second["chunks_written"] == 0


@pytest.mark.integration
def test_chunks_record_embedding_model():
    snapshot = stats()
    assert snapshot["chunks"] > 0
    assert MODEL_NAME in snapshot["models"]