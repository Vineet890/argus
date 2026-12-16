import re
from dataclasses import dataclass

CITATION_PATTERN = re.compile(r"\[(\d+)\]")


@dataclass
class Citation:
    label: int
    chunk_id: int
    source_id: str
    title: str
    section: str | None


def assemble_context(hits: list[dict]) -> tuple[str, list[Citation]]:
    blocks: list[str] = []
    citations: list[Citation] = []

    for label, hit in enumerate(hits, start=1):
        section = hit.get("section") or "Untitled section"
        blocks.append(f"[{label}] {hit['title']} - {section}\n{hit['content']}")
        citations.append(
            Citation(
                label=label,
                chunk_id=hit["id"],
                source_id=hit["source_id"],
                title=hit["title"],
                section=hit.get("section"),
            )
        )

    return "\n\n".join(blocks), citations


def validate_citations(text: str, citations: list[Citation]) -> list[int]:
    allowed = {citation.label for citation in citations}
    used = {int(match) for match in CITATION_PATTERN.findall(text)}
    return sorted(used - allowed)


def should_abstain(hits: list[dict], min_score: float = 0.0) -> bool:
    """Provisional gate. 0 logit = 50% under sigmoid, but the reranker was
    trained on MS MARCO web passages, not SEC filings, so this boundary is
    NOT calibrated for our domain. Do not wire as a hard gate until
    calibrated on labelled pairs."""
    if not hits:
        return True
    return max(hit["rerank_score"] for hit in hits) < min_score