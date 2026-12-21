"""Lazy, CPU-bounded embedding engine for BAAI/bge-small-en-v1.5 (384-d)."""

from __future__ import annotations

import math
from typing import Any

from packages.core.config import get_settings
from packages.core.ml_runtime import configure_ml_runtime, ml_inference_slot

MODEL_NAME = "BAAI/bge-small-en-v1.5"
DIMENSION = 384
QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "

_model: Any | None = None


def is_loaded() -> bool:
    return _model is not None


def get_model() -> Any:
    global _model
    if _model is None:
        configure_ml_runtime()
        from sentence_transformers import SentenceTransformer

        _model = SentenceTransformer(MODEL_NAME)
    return _model


def token_length(text: str) -> int:
    with ml_inference_slot():
        return len(
            get_model().tokenizer.encode(text, add_special_tokens=False, verbose=False)
        )


def embed_documents(texts: list[str], batch_size: int | None = None) -> list[list[float]]:
    if not texts:
        return []
    size = batch_size or get_settings().embed_batch_size
    with ml_inference_slot():
        vectors = get_model().encode(
            texts,
            convert_to_numpy=True,
            normalize_embeddings=True,
            batch_size=size,
            show_progress_bar=False,
        )
        return vectors.tolist()


def embed_query(text: str) -> list[float]:
    with ml_inference_slot():
        vector = get_model().encode(
            QUERY_INSTRUCTION + text,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return vector.tolist()


def embed(text: str) -> list[float]:
    return embed_documents([text])[0]


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if len(vec_a) != len(vec_b) or not vec_a:
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return float(dot / (norm_a * norm_b))
