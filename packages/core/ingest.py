from pathlib import Path

from packages.core.chunking import chunk_document
from packages.core.embeddings import MODEL_NAME, embed_documents
from packages.db.repository import replace_chunks, stats, upsert_document


def ingest_file(
    path: Path,
    source_id: str,
    title: str,
    source_type: str,
    metadata: dict | None = None,
) -> dict:
    raw_text = path.read_text(encoding="utf-8")

    document_id, changed = upsert_document(
        source_id=source_id,
        title=title,
        source_type=source_type,
        raw_text=raw_text,
        metadata=metadata,
    )

    if not changed:
        return {"document_id": document_id, "status": "unchanged", "chunks_written": 0}

    chunks = chunk_document(raw_text)
    vectors = embed_documents([chunk.text for chunk in chunks])
    written = replace_chunks(document_id, chunks, vectors, MODEL_NAME)

    return {"document_id": document_id, "status": "ingested", "chunks_written": written}


if __name__ == "__main__":
    result = ingest_file(
        Path("data/documents/aapl_risk_factors.txt"),
        source_id="fixture:aapl-risk-factors-v1",
        title="Apple Inc. - Risk Factors (fixture excerpt)",
        source_type="fixture",
        metadata={"ticker": "AAPL"},
    )
    print(result)
    print(stats())

def ingest_text(
    source_id: str,
    title: str,
    source_type: str,
    raw_text: str,
    url: str | None = None,
    published_at=None,
    metadata: dict | None = None,
) -> dict:
    document_id, changed = upsert_document(
        source_id=source_id,
        title=title,
        source_type=source_type,
        raw_text=raw_text,
        url=url,
        published_at=published_at,
        metadata=metadata,
    )

    if not changed:
        return {"document_id": document_id, "status": "unchanged", "chunks_written": 0}

    chunks = chunk_document(raw_text)
    vectors = embed_documents([chunk.text for chunk in chunks])
    written = replace_chunks(document_id, chunks, vectors, MODEL_NAME)
    return {"document_id": document_id, "status": "ingested", "chunks_written": written}


def ingest_file(
    path: Path,
    source_id: str,
    title: str,
    source_type: str,
    metadata: dict | None = None,
) -> dict:
    return ingest_text(
        source_id=source_id,
        title=title,
        source_type=source_type,
        raw_text=path.read_text(encoding="utf-8"),
        metadata=metadata,
    )