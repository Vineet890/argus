"""Hybrid pgvector + PostgreSQL FTS retrieval with RRF fusion and embedding-space guard."""

from __future__ import annotations

from packages.core.embeddings import MODEL_NAME, embed_query
from packages.db.connection import pooled_connection

EXCLUDED_SOURCE_TYPES = ["fixture", "test"]

VECTOR_SQL = """
    SELECT c.id, c.content, c.section, c.document_id, c.content_hash,
           c.embedding_model, c.metadata AS chunk_metadata,
           d.source_id, d.title, d.source_type, d.url, d.published_at, d.ingested_at,
           d.metadata,
           1 - (c.embedding <=> %(query)s::vector) AS score
    FROM chunks c
    JOIN documents d ON d.id = c.document_id
    WHERE (%(ticker)s::text IS NULL OR d.metadata->>'ticker' = %(ticker)s)
      AND c.embedding_model = %(embedding_model)s
      AND NOT (d.source_type = ANY(%(excluded)s))
    ORDER BY c.embedding <=> %(query)s::vector
    LIMIT %(limit)s
"""

LEXICAL_SQL = """
    SELECT c.id, c.content, c.section, c.document_id, c.content_hash,
           c.embedding_model, c.metadata AS chunk_metadata,
           d.source_id, d.title, d.source_type, d.url, d.published_at, d.ingested_at,
           d.metadata,
           ts_rank(c.content_tsv, websearch_to_tsquery('english', %(q)s)) AS score
    FROM chunks c
    JOIN documents d ON d.id = c.document_id
    WHERE c.content_tsv @@ websearch_to_tsquery('english', %(q)s)
      AND (%(ticker)s::text IS NULL OR d.metadata->>'ticker' = %(ticker)s)
      AND NOT (d.source_type = ANY(%(excluded)s))
    ORDER BY score DESC
    LIMIT %(limit)s
"""


def _rows_to_dicts(cur) -> list[dict]:
    columns = [desc.name for desc in cur.description]
    out: list[dict] = []
    for row in cur.fetchall():
        item = dict(zip(columns, row))
        chunk_meta = item.pop("chunk_metadata", None) or {}
        if "locator" in chunk_meta and "locator" not in item:
            item["locator"] = chunk_meta["locator"]
        out.append(item)
    return out


def vector_search(
    query: str,
    limit: int = 20,
    ticker: str | None = None,
    *,
    conn=None,
) -> list[dict]:
    bounded = max(1, min(limit, 50))
    vector = embed_query(query)
    params = {
        "query": vector,
        "ticker": ticker,
        "limit": bounded,
        "embedding_model": MODEL_NAME,
        "excluded": EXCLUDED_SOURCE_TYPES,
    }
    if conn is not None:
        with conn.cursor() as cur:
            cur.execute(VECTOR_SQL, params)
            return _rows_to_dicts(cur)
    with pooled_connection() as pooled:
        with pooled.cursor() as cur:
            cur.execute(VECTOR_SQL, params)
            return _rows_to_dicts(cur)


def lexical_search(
    query: str,
    limit: int = 20,
    ticker: str | None = None,
    *,
    conn=None,
) -> list[dict]:
    bounded = max(1, min(limit, 50))
    params = {
        "q": query,
        "ticker": ticker,
        "limit": bounded,
        "excluded": EXCLUDED_SOURCE_TYPES,
    }
    if conn is not None:
        with conn.cursor() as cur:
            cur.execute(LEXICAL_SQL, params)
            return _rows_to_dicts(cur)
    with pooled_connection() as pooled:
        with pooled.cursor() as cur:
            cur.execute(LEXICAL_SQL, params)
            return _rows_to_dicts(cur)


def fuse_rrf(
    vector_hits: list[dict],
    lexical_hits: list[dict],
    k: int = 60,
    top_k: int = 5,
) -> list[dict]:
    scores: dict[int, float] = {}
    payload: dict[int, dict] = {}
    ranks: dict[int, dict[str, int]] = {}

    for channel, hits in (("vector", vector_hits), ("lexical", lexical_hits)):
        for rank, hit in enumerate(hits, start=1):
            chunk_id = hit["id"]
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
            payload[chunk_id] = hit
            ranks.setdefault(chunk_id, {})[channel] = rank

    ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)

    seen: set = set()
    results: list[dict] = []
    for chunk_id, score in ordered:
        hit = payload[chunk_id]
        fingerprint = hit.get("content_hash") or chunk_id
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        results.append(
            {**hit, "rrf_score": score, "channel_ranks": ranks.get(chunk_id, {})}
        )
        if len(results) >= top_k:
            break
    return results


def hybrid_search(
    query: str,
    top_k: int = 5,
    ticker: str | None = None,
    candidates: int = 20,
) -> list[dict]:
    bounded_candidates = max(1, min(candidates, 50))
    bounded_top_k = max(1, min(top_k, 50))
    with pooled_connection() as conn:
        vector_hits = vector_search(
            query, limit=bounded_candidates, ticker=ticker, conn=conn
        )
        lexical_hits = lexical_search(
            query, limit=bounded_candidates, ticker=ticker, conn=conn
        )
    return fuse_rrf(vector_hits, lexical_hits, top_k=bounded_top_k)


if __name__ == "__main__":
    for probe in ["trade embargoes disrupt logistics", "embargoes", "gross margin"]:
        print(f"\n=== {probe!r} ===")
        for hit in hybrid_search(probe, top_k=2):
            print(
                f"[{hit['rrf_score']:.4f}] {hit['title'][:40]} / {hit['section']}: "
                f"{hit['content'][:80]}..."
            )
