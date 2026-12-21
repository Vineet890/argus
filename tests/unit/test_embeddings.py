import pytest

from packages.core.embeddings import cosine_similarity, embed


def test_cosine_similarity_pure_python():
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert cosine_similarity([0.0, 0.0], [1.0, 0.0]) == 0.0


@pytest.mark.integration
def test_semantic_similarity():
    text_a = "Apple faces new supply chain sanctions."
    text_b = "Foreign trade embargoes disrupt logistics."
    text_c = "Tesla releases a new red sports car."

    vec_a = embed(text_a)
    vec_b = embed(text_b)
    vec_c = embed(text_c)

    assert cosine_similarity(vec_a, vec_b) > cosine_similarity(vec_a, vec_c)
