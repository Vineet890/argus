from packages.db.search import fuse_rrf


def test_agreement_beats_single_list():
    shared = {"id": 1, "content": "both"}
    only_vector = {"id": 2, "content": "vector only"}
    only_lexical = {"id": 3, "content": "lexical only"}

    fused = fuse_rrf([shared, only_vector], [shared, only_lexical], top_k=3)

    assert fused[0]["id"] == 1
    assert fused[0]["rrf_score"] > fused[1]["rrf_score"]


def test_top_k_limits_results():
    hits = [{"id": i, "content": str(i)} for i in range(10)]
    assert len(fuse_rrf(hits, [], top_k=3)) == 3