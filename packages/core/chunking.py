"""Structure-aware document chunking with optional offline token counter."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from packages.core.embeddings import get_model, token_length

SEPARATORS = ["\n\n", "\n", ". ", " "]


@dataclass
class Chunk:
    index: int
    section: str | None
    text: str
    token_count: int
    locator: str | None = None


def _hard_split(
    text: str,
    max_tokens: int,
    token_counter: Callable[[str], int] | None = None,
) -> list[str]:
    if token_counter is None:
        tokenizer = get_model().tokenizer
        ids = tokenizer.encode(text, add_special_tokens=False)
        return [
            tokenizer.decode(ids[i : i + max_tokens], skip_special_tokens=True)
            for i in range(0, len(ids), max_tokens)
        ]
    words = text.split()
    if not words:
        return [text]
    chunks: list[str] = []
    cur: list[str] = []
    for word in words:
        candidate = " ".join([*cur, word])
        if cur and token_counter(candidate) > max_tokens:
            chunks.append(" ".join(cur))
            cur = [word]
        else:
            cur.append(word)
    if cur:
        chunks.append(" ".join(cur))
    return chunks


def _split_recursive(
    text: str,
    max_tokens: int,
    separators: list[str],
    count_fn: Callable[[str], int],
    custom_counter: bool,
) -> list[str]:
    if count_fn(text) <= max_tokens:
        return [text]
    if not separators:
        return _hard_split(text, max_tokens, count_fn if custom_counter else None)

    sep, rest = separators[0], separators[1:]
    parts = text.split(sep)
    pieces: list[str] = []
    for i, part in enumerate(parts):
        piece = part + (sep if i < len(parts) - 1 else "")
        if not piece.strip():
            continue
        if count_fn(piece) <= max_tokens:
            pieces.append(piece)
        else:
            pieces.extend(
                _split_recursive(piece, max_tokens, rest, count_fn, custom_counter)
            )
    return pieces


def _merge(
    pieces: list[str],
    max_tokens: int,
    overlap_tokens: int,
    count_fn: Callable[[str], int],
) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    for piece in pieces:
        size = count_fn(piece)
        if current and current_len + size > max_tokens:
            chunks.append("".join(current))
            tail: list[str] = []
            tail_len = 0
            for previous in reversed(current):
                prev_size = count_fn(previous)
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
    text: str,
    max_tokens: int = 256,
    overlap_tokens: int = 32,
    token_counter: Callable[[str], int] | None = None,
) -> list[Chunk]:
    chunks: list[Chunk] = []
    index = 0
    custom_counter = token_counter is not None
    count_fn = token_counter or token_length

    for sec_idx, (title, body) in enumerate(_split_sections(text), start=1):
        pieces = _split_recursive(body, max_tokens, SEPARATORS, count_fn, custom_counter)
        for para_idx, merged in enumerate(
            _merge(pieces, max_tokens, overlap_tokens, count_fn), start=1
        ):
            cleaned = merged.strip()
            if not cleaned:
                continue
            chunks.append(
                Chunk(
                    index=index,
                    section=title,
                    text=cleaned,
                    token_count=count_fn(cleaned),
                    locator=f"sec-{sec_idx}:p-{para_idx}",
                )
            )
            index += 1

    return chunks
