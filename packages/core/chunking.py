from dataclasses import dataclass

from packages.core.embeddings import get_model, token_length

SEPARATORS = ["\n\n", "\n", ". ", " "]


@dataclass
class Chunk:
    index: int
    section: str | None
    text: str
    token_count: int


def _hard_split(text: str, max_tokens: int) -> list[str]:
    tokenizer = get_model().tokenizer
    ids = tokenizer.encode(text, add_special_tokens=False)
    return [
        tokenizer.decode(ids[i : i + max_tokens], skip_special_tokens=True)
        for i in range(0, len(ids), max_tokens)
    ]


def _split_recursive(text: str, max_tokens: int, separators: list[str]) -> list[str]:
    if token_length(text) <= max_tokens:
        return [text]
    if not separators:
        return _hard_split(text, max_tokens)

    sep, rest = separators[0], separators[1:]
    parts = text.split(sep)
    pieces: list[str] = []
    for i, part in enumerate(parts):
        piece = part + (sep if i < len(parts) - 1 else "")
        if not piece.strip():
            continue
        if token_length(piece) <= max_tokens:
            pieces.append(piece)
        else:
            pieces.extend(_split_recursive(piece, max_tokens, rest))
    return pieces


def _merge(pieces: list[str], max_tokens: int, overlap_tokens: int) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    for piece in pieces:
        size = token_length(piece)
        if current and current_len + size > max_tokens:
            chunks.append("".join(current))
            tail: list[str] = []
            tail_len = 0
            for previous in reversed(current):
                prev_size = token_length(previous)
                if tail_len + prev_size > overlap_tokens:
                    break
                tail.insert(0, previous)
                tail_len += prev_size
            if tail_len + size > max_tokens:
                tail, tail_len = [], 0
            current, current_len = tail, tail_len
        current.append(piece)
        current_len += size

    if current:
        chunks.append("".join(current))
    return chunks


def _split_sections(text: str) -> list[tuple[str | None, str]]:
    sections: list[tuple[str | None, str]] = []
    title: str | None = None
    buffer: list[str] = []

    for line in text.splitlines():
        if line.startswith("#"):
            if buffer:
                sections.append((title, "\n".join(buffer)))
                buffer = []
            title = line.lstrip("#").strip()
        else:
            buffer.append(line)

    if buffer:
        sections.append((title, "\n".join(buffer)))
    return sections


def chunk_document(
    text: str, max_tokens: int = 256, overlap_tokens: int = 32
) -> list[Chunk]:
    chunks: list[Chunk] = []
    index = 0

    for title, body in _split_sections(text):
        pieces = _split_recursive(body, max_tokens, SEPARATORS)
        for merged in _merge(pieces, max_tokens, overlap_tokens):
            cleaned = merged.strip()
            if not cleaned:
                continue
            chunks.append(
                Chunk(
                    index=index,
                    section=title,
                    text=cleaned,
                    token_count=token_length(cleaned),
                )
            )
            index += 1

    return chunks