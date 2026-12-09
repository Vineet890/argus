import pytest

from packages.core.embeddings import cosine_similarity, embed


def test_semantic_similarity():
    text_a = "Apple faces new supply chain sanctions."
    text_b = "Foreign trade embargoes disrupt logistics."
    text_c = "Tesla releases a new red sports car."

    vec_a = embed(text_a)
    vec_b = embed(text_b)
    vec_c = embed(text_c)

    score_ab = cosine_similarity(vec_a, vec_b)
    score_ac = cosine_similarity(vec_a, vec_c)

    print(f"\nScore A vs B (Meaning match): {score_ab:.3f}")
    print(f"Score A vs C (Meaning mismatch): {score_ac:.3f}")

    assert score_ab > score_ac