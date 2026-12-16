"""DEPRECATED: in-memory prototype. Superseded by packages/db/search.py.
Retained only until evals.py is re-baselined against the real corpus."""
from packages.core.embeddings import cosine_similarity, embed, embed_query


class VectorStore:
    def __init__(self) -> None:
        self.chunks: list[dict] = []

    def add(self, text: str, metadata: dict | None = None) -> None:
        vector = embed(text)
        self.chunks.append({
            "text": text,
            "vector": vector,
            "metadata": metadata or {},
        })

    def search(self, query: str, top_k: int = 3) -> list[dict]:
        query_vector = embed_query(query)
        
        scored = []
        for chunk in self.chunks:
            score = cosine_similarity(query_vector, chunk["vector"])
            scored.append((score, chunk))
        
        scored.sort(key=lambda x: x[0], reverse=True)
        
        results = []
        for score, chunk in scored[:top_k]:
            results.append({
                "text": chunk["text"],
                "score": score,
                "metadata": chunk["metadata"],
            })
        
        return results


def chunk_text(text: str, chunk_size: int = 500, overlap: int = 50) -> list[str]:
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end]
        if chunk.strip():
            chunks.append(chunk)
        start += chunk_size - overlap
    return chunks