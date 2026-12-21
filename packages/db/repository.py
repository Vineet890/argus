"""PostgreSQL repository for documents and chunks (uses bounded connection pool)."""

from __future__ import annotations

import hashlib
from datetime import datetime

from psycopg.types.json import Jsonb

from packages.core.chunking import Chunk
from packages.db.connection import pooled_connection


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def upsert_document(
    source_id: str,
    title: str,
    source_type: str,
    raw_text: str,
    url: str | None = None,
    published_at: datetime | None = None,
    metadata: dict | None = None,
) -> tuple[int, bool]:
    digest = content_hash(raw_text)
    with pooled_connection() as conn:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, content_hash FROM documents WHERE source_id = %s",
                    (source_id,),
                )
                existing = cur.fetchone()

                if existing is not None:
                    document_id, old_hash = existing
                    if old_hash == digest:
                        return document_id, False
                    cur.execute(
                        """
                        UPDATE documents
                        SET title = %s, source_type = %s, url = %s, published_at = %s,
                            content_hash = %s, raw_text = %s, metadata = %s,
                            ingested_at = now()
                        WHERE id = %s
                        """,
                        (
                            title,
                            source_type,
                            url,
                            published_at,
                            digest,
                            raw_text,
                            Jsonb(metadata or {}),
                            document_id,
                        ),
                    )
                    return document_id, True

                cur.execute(
                    """
                    INSERT INTO documents
                        (source_id, title, source_type, url, published_at,
                         content_hash, raw_text, metadata)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (
                        source_id,
                        title,
                        source_type,
                        url,
                        published_at,
                        digest,
                        raw_text,
                        Jsonb(metadata or {}),
                    ),
                )
                return cur.fetchone()[0], True


def replace_chunks(
    document_id: int,
    chunks: list[Chunk],
    embeddings: list[list[float]],
    model_name: str,
) -> int:
    if len(chunks) != len(embeddings):
        raise ValueError("chunks and embeddings must be the same length")

    rows = [
        (
            document_id,
            chunk.index,
            chunk.section,
            chunk.text,
            content_hash(chunk.text),
            chunk.token_count,
            vector,
            model_name,
            Jsonb({"locator": chunk.locator} if chunk.locator else {}),
        )
        for chunk, vector in zip(chunks, embeddings)
    ]

    with pooled_connection() as conn:
        with conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM chunks WHERE document_id = %s", (document_id,))
                cur.executemany(
                    """
                    INSERT INTO chunks
                        (document_id, chunk_index, section, content, content_hash,
                         token_count, embedding, embedding_model, metadata)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    rows,
                )
        return len(rows)


def stats() -> dict:
    with pooled_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM documents")
            documents = cur.fetchone()[0]
            cur.execute("SELECT count(*) FROM chunks")
            chunks = cur.fetchone()[0]
            cur.execute(
                "SELECT embedding_model, count(*) FROM chunks GROUP BY embedding_model"
            )
            models = {row[0]: row[1] for row in cur.fetchall()}
        return {"documents": documents, "chunks": chunks, "models": models}


def delete_document(source_id: str) -> bool:
    with pooled_connection() as conn:
        with conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM documents WHERE source_id = %s", (source_id,))
                return cur.rowcount > 0
