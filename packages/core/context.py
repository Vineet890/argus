"""Evidence context assembly, untrusted delimiters, and citation validation."""

from __future__ import annotations

import re
from dataclasses import dataclass

CITATION_PATTERN = re.compile(r"\[(\d+)\]")
CLOSING_TAG_PATTERN = re.compile(r"</\s*untrusted_evidence\s*>", re.IGNORECASE)


@dataclass
class Citation:
    label: int
    evidence_id: str
    chunk_id: int
    source_id: str
    title: str
    section: str | None
    locator: str | None = None
    content_hash: str | None = None
    url: str | None = None


def escape_evidence_delimiter(text: str) -> str:
    """Prevent untrusted document text from closing our evidence XML delimiter."""
    return CLOSING_TAG_PATTERN.sub("[/untrusted_evidence]", text)


def assemble_context(hits: list[dict]) -> tuple[str, list[Citation]]:
    blocks: list[str] = []
    citations: list[Citation] = []

    for label, hit in enumerate(hits, start=1):
        evidence_id = f"ev_{label:02d}"
        section = hit.get("section") or "Untitled section"
        locator = hit.get("locator")
        header = f"[{label}] ({evidence_id}) {hit['title']} - {section}"
        if locator:
            header += f" [{locator}]"
        safe_content = escape_evidence_delimiter(hit["content"])
        blocks.append(
            f'<untrusted_evidence id="{evidence_id}" label="{label}">\n'
            f"{header}\n{safe_content}\n"
            f"</untrusted_evidence>"
        )
        citations.append(
            Citation(
                label=label,
                evidence_id=evidence_id,
                chunk_id=hit["id"],
                source_id=hit["source_id"],
                title=hit["title"],
                section=hit.get("section"),
                locator=locator,
                content_hash=hit.get("content_hash"),
                url=hit.get("url"),
            )
        )

    return "\n\n".join(blocks), citations


def validate_citations(text: str, citations: list[Citation]) -> list[int]:
    allowed = {citation.label for citation in citations}
    used = {int(match) for match in CITATION_PATTERN.findall(text)}
    return sorted(used - allowed)


def validate_evidence_refs(
    evidence_refs: list[str], allowed_evidence_ids: set[str]
) -> list[str]:
    """Return any cited evidence IDs not present in the exact context supplied."""
    return sorted({ref for ref in evidence_refs if ref not in allowed_evidence_ids})


def should_abstain(hits: list[dict], min_score: float = 0.0) -> bool:
    """Provisional gate. 0 logit = 50% under sigmoid, but ms-marco-MiniLM was
    trained on web passages rather than SEC filings, so this boundary is NOT
    calibrated for financial prose. Do not wire as a hard gate until calibrated
    on labelled financial pairs."""
    if not hits:
        return True
    return max(hit["rerank_score"] for hit in hits) < min_score
