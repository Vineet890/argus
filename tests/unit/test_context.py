from packages.core.context import assemble_context, should_abstain, validate_citations

HITS = [
    {"id": 10, "content": "alpha", "title": "Doc", "section": "A", "source_id": "s1"},
    {"id": 11, "content": "beta", "title": "Doc", "section": "B", "source_id": "s1"},
]


def test_labels_are_sequential_and_traceable():
    block, citations = assemble_context(HITS)
    assert "[1]" in block and "[2]" in block
    assert [c.chunk_id for c in citations] == [10, 11]


def test_fabricated_citation_is_detected():
    _, citations = assemble_context(HITS)
    assert validate_citations("as shown in [1] and [9]", citations) == [9]


def test_valid_citations_pass():
    _, citations = assemble_context(HITS)
    assert validate_citations("as shown in [1] and [2]", citations) == []


def test_abstention_policy():
    assert should_abstain([]) is True
    assert should_abstain([{"rerank_score": -2.0}]) is True
    assert should_abstain([{"rerank_score": 1.5}]) is False