from sentence_transformers import CrossEncoder

RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"

_reranker: CrossEncoder | None = None


def get_reranker() -> CrossEncoder:
    global _reranker
    if _reranker is None:
        _reranker = CrossEncoder(RERANKER_MODEL)
    return _reranker


def rerank(query: str, hits: list[dict], top_k: int = 3) -> list[dict]:
    if not hits:
        return []

    pairs = [(query, hit["content"]) for hit in hits]
    scores = get_reranker().predict(pairs, show_progress_bar=False)

    scored = [{**hit, "rerank_score": float(score)} for hit, score in zip(hits, scores)]
    scored.sort(key=lambda hit: hit["rerank_score"], reverse=True)
    return scored[:top_k]