from packages.core.embeddings import embed_query
from packages.db.connection import get_connection

EXCLUDED_SOURCE_TYPES = ["fixture", "test"]

VECTOR_SQL = """
    SELECT c.id, c.content, c.section, c.document_id, c.content_hash,
           d.source_id, d.title, d.metadata,
           1 - (c.embedding <=> %(query)s::vector) AS score
    FROM chunks c
    JOIN documents d ON d.id = c.document_id
    WHERE (%(ticker)s::text IS NULL OR d.metadata->>'ticker' = %(ticker)s)
      AND NOT (d.source_type = ANY(%(excluded)s))
    ORDER BY c.embedding <=> %(query)s::vector
    LIMIT %(limit)s
"""

LEXICAL_SQL = """
    SELECT c.id, c.content, c.section, c.document_id, c.content_hash,
           d.source_id, d.title, d.metadata,
           ts_rank(c.content_tsv, websearch_to_tsquery('english', %(q)s)) AS score
    FROM chunks c
    JOIN documents d ON d.id = c.document_id
    WHERE c.content_tsv @@ websearch_to_tsquery('english', %(q)s)
      AND (%(ticker)s::text IS NULL OR d.metadata->>'ticker' = %(ticker)s)
      AND NOT (d.source_type = ANY(%(excluded)s))
    ORDER BY score DESC
    LIMIT %(limit)s
"""


def vector_search(
    query: str, limit: int = 20, ticker: str | None = None
) -> list[dict]:
    vector = embed_query(query)
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                VECTOR_SQL,
                {
                    "query": vector,
                    "ticker": ticker,
                    "limit": limit,
                    "excluded": EXCLUDED_SOURCE_TYPES,
                },
            )
            columns = [desc.name for desc in cur.description]
            return [dict(zip(columns, row)) for row in cur.fetchall()]
    finally:
        conn.close()


def lexical_search(
    query: str, limit: int = 20, ticker: str | None = None
) -> list[dict]:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                LEXICAL_SQL,
                {
                    "q": query,
                    "ticker": ticker,
                    "limit": limit,
                    "excluded": EXCLUDED_SOURCE_TYPES,
                },
            )
            columns = [desc.name for desc in cur.description]
            return [dict(zip(columns, row)) for row in cur.fetchall()]
    finally:
        conn.close()


def fuse_rrf(
    vector_hits: list[dict],
    lexical_hits: list[dict],
    k: int = 60,
    top_k: int = 5,
) -> list[dict]:
    scores: dict[int, float] = {}
    payload: dict[int, dict] = {}

    for hits in (vector_hits, lexical_hits):
        for rank, hit in enumerate(hits, start=1):
            chunk_id = hit["id"]
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
            payload[chunk_id] = hit

    ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)

    seen: set = set()
    results: list[dict] = []
    for chunk_id, score in ordered:
        hit = payload[chunk_id]
        fingerprint = hit.get("content_hash") or chunk_id
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        results.append({**hit, "rrf_score": score})
        if len(results) >= top_k:
            break
    return results


def hybrid_search(
    query: str,
    top_k: int = 5,
    ticker: str | None = None,
    candidates: int = 20,
) -> list[dict]:
    vector_hits = vector_search(query, limit=candidates, ticker=ticker)
    lexical_hits = lexical_search(query, limit=candidates, ticker=ticker)
    return fuse_rrf(vector_hits, lexical_hits, top_k=top_k)


if __name__ == "__main__":
    for probe in ["trade embargoes disrupt logistics", "embargoes", "gross margin"]:
        print(f"\n=== {probe!r} ===")
        for hit in hybrid_search(probe, top_k=2):
            print(f"[{hit['rrf_score']:.4f}] {hit['title'][:40]} / {hit['section']}: {hit['content'][:80]}...")