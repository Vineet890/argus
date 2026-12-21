import pytest

from packages.core.chunking import chunk_document

SAMPLE = """# Item 1A. Risk Factors

Apple relies on a complex global supply chain. Disruptions could affect results.

## Supply Chain

Foreign trade sanctions may impact key suppliers in Asia.

## Competition

The market is highly competitive with aggressive pricing.
"""


def _word_count(text: str) -> int:
    return len(text.split())


def test_sections_are_tracked():
    chunks = chunk_document(SAMPLE, token_counter=_word_count)
    assert "Item 1A. Risk Factors" in {c.section for c in chunks}


def test_chunks_respect_token_budget():
    chunks = chunk_document(SAMPLE, max_tokens=10, overlap_tokens=2, token_counter=_word_count)
    assert all(c.token_count <= 10 for c in chunks)


def test_indices_are_sequential():
    chunks = chunk_document(SAMPLE, token_counter=_word_count)
    assert [c.index for c in chunks] == list(range(len(chunks)))


def test_no_empty_chunks():
    chunks = chunk_document(SAMPLE, token_counter=_word_count)
    assert all(c.text.strip() for c in chunks)


def test_locators_are_assigned():
    chunks = chunk_document(SAMPLE, token_counter=_word_count)
    assert all(c.locator and c.locator.startswith("sec-") for c in chunks)


@pytest.mark.integration
def test_chunks_respect_hf_tokenizer_budget():
    chunks = chunk_document(SAMPLE, max_tokens=32, overlap_tokens=4)
    assert all(c.token_count <= 32 for c in chunks)
