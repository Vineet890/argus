"""Document ingestion pipeline with hashing, bounds, and cooperative pause."""

from __future__ import annotations

import hashlib
import threading
from datetime import datetime
from pathlib import Path

from packages.core.chunking import chunk_document
from packages.core.embeddings import MODEL_NAME, embed_documents
from packages.db.repository import replace_chunks, stats, upsert_document

MAX_DOCUMENT_BYTES = 5 * 1024 * 1024
ALLOWED_SOURCE_TYPES = frozenset({"sec_10k", "news", "manual", "fixture", "test"})

_PAUSE_EVENT = threading.Event()


def pause_ingestion() -> None:
    _PAUSE_EVENT.set()


def resume_ingestion() -> None:
    _PAUSE_EVENT.clear()


def is_ingestion_paused() -> bool:
    return _PAUSE_EVENT.is_set()


def ingest_text(
    source_id: str,
    title: str,
    source_type: str,
    raw_text: str,
    url: str | None = None,
    published_at: datetime | None = None,
    metadata: dict | None = None,
    *,
    raw_content_hash: str | None = None,
) -> dict:
    if is_ingestion_paused():
        return {"document_id": None, "status": "paused", "chunks_written": 0}
    if not source_id or not source_id.strip():
        raise ValueError("source_id must not be empty")
    if source_type not in ALLOWED_SOURCE_TYPES:
        raise ValueError(f"Unsupported source_type: {source_type!r}")
    encoded = raw_text.encode("utf-8")
    if len(encoded) > MAX_DOCUMENT_BYTES:
        raise ValueError(
            f"Document exceeds maximum allowed size ({MAX_DOCUMENT_BYTES} bytes)"
        )

    meta = dict(metadata or {})
    meta.setdefault(
        "raw_content_hash",
        raw_content_hash or hashlib.sha256(encoded).hexdigest(),
    )

    document_id, changed = upsert_document(
        source_id=source_id.strip(),
        title=title.strip()[:512],
        source_type=source_type,
        raw_text=raw_text,
        url=url,
        published_at=published_at,
        metadata=meta,
    )

    if not changed:
        return {"document_id": document_id, "status": "unchanged", "chunks_written": 0}

    chunks = chunk_document(raw_text)
    if not chunks:
        return {"document_id": document_id, "status": "empty", "chunks_written": 0}

    vectors = embed_documents([chunk.text for chunk in chunks])
    written = replace_chunks(document_id, chunks, vectors, MODEL_NAME)
    if source_type == "sec_10k":
        _notify_filing(source_id, title, metadata or {})
    return {"document_id": document_id, "status": "ingested", "chunks_written": written}


def _notify_filing(source_id: str, title: str, metadata: dict) -> None:
    """Fail-open filing notification for watched issuers (dedupe by accession)."""
    try:
        from packages.db import notifications as notif

        accession = str(metadata.get("accession") or source_id)
        ticker = str(metadata.get("ticker") or "").upper()
        if not ticker:
            return
        for tenant_id, watched in notif.watchlist_pairs():
            if watched == ticker:
                notif.emit_filing_digest(
                    tenant_id=tenant_id, issuer=ticker,
                    accessions=[accession],
                    title=f"New {ticker} filing indexed",
                )
    except Exception:  # noqa: BLE001 -- fail-open notification boundary
        pass  # notification delivery never affects ingest


def ingest_file(
    path: Path,
    source_id: str,
    title: str,
    source_type: str,
    metadata: dict | None = None,
) -> dict:
    if path.stat().st_size > MAX_DOCUMENT_BYTES:
        raise ValueError(
            f"File exceeds maximum allowed size ({MAX_DOCUMENT_BYTES} bytes)"
        )
    raw_bytes = path.read_bytes()
    raw_hash = hashlib.sha256(raw_bytes).hexdigest()
    raw_text = raw_bytes.decode("utf-8")
    return ingest_text(
        source_id=source_id,
        title=title,
        source_type=source_type,
        raw_text=raw_text,
        metadata=metadata,
        raw_content_hash=raw_hash,
    )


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
