"""Section-aware chunking.

Two rules shape this:

1. A chunk never spans a page boundary, so the page number attached to it is always
   truthful.
2. A chunk never spans a section boundary, so the section label is always truthful.

Within those constraints, blocks are packed towards a target size and long blocks
are split on sentence boundaries with a configurable overlap.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.rag.extractors import ExtractedDocument, TextBlock

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")


@dataclass
class Chunk:
    chunk_index: int
    text: str
    page_number: int | None
    section: str | None

    @property
    def char_count(self) -> int:
        return len(self.text)


def _split_long_text(text: str, target: int, overlap: int) -> list[str]:
    """Split on sentence boundaries, packing towards ``target`` characters."""
    if len(text) <= target:
        return [text]

    sentences = _SENTENCE_END.split(text)
    pieces: list[str] = []
    current: list[str] = []
    length = 0

    for sentence in sentences:
        # A single sentence longer than the target is cut on whitespace.
        if len(sentence) > target:
            if current:
                pieces.append(" ".join(current))
                current, length = [], 0
            words = sentence.split()
            buffer: list[str] = []
            buffer_len = 0
            for word in words:
                if buffer_len + len(word) + 1 > target and buffer:
                    pieces.append(" ".join(buffer))
                    buffer, buffer_len = [], 0
                buffer.append(word)
                buffer_len += len(word) + 1
            if buffer:
                pieces.append(" ".join(buffer))
            continue

        if length + len(sentence) + 1 > target and current:
            pieces.append(" ".join(current))
            # Carry the tail of the previous piece forward so a fact split across
            # the boundary is still retrievable from both sides.
            if overlap > 0:
                tail = " ".join(current)[-overlap:]
                current, length = [tail], len(tail)
            else:
                current, length = [], 0
        current.append(sentence)
        length += len(sentence) + 1

    if current:
        pieces.append(" ".join(current))
    return [p.strip() for p in pieces if p.strip()]


def chunk_document(
    document: ExtractedDocument, *, target_chars: int = 900, overlap_chars: int = 150
) -> list[Chunk]:
    chunks: list[Chunk] = []
    index = 0

    # Group consecutive blocks that share the same (page, section) so short
    # paragraphs are packed together rather than becoming useless one-line chunks.
    groups: list[tuple[int | None, str | None, list[TextBlock]]] = []
    for block in document.blocks:
        key = (block.page_number, block.section)
        if groups and (groups[-1][0], groups[-1][1]) == key:
            groups[-1][2].append(block)
        else:
            groups.append((block.page_number, block.section, [block]))

    for page_number, section, blocks in groups:
        buffer: list[str] = []
        buffer_len = 0

        # page_number and section are bound as defaults rather than captured from the
        # enclosing loop, so the closure can never pick up a later group's values.
        def flush(
            buf: list[str],
            page_number: int | None = page_number,
            section: str | None = section,
        ) -> None:
            nonlocal index
            text = "\n\n".join(buf).strip()
            if not text:
                return
            for piece in _split_long_text(text, target_chars, overlap_chars):
                chunks.append(
                    Chunk(
                        chunk_index=index,
                        text=piece,
                        page_number=page_number,
                        section=section,
                    )
                )
                index += 1

        for block in blocks:
            text = block.text.strip()
            if not text:
                continue
            if buffer_len + len(text) > target_chars and buffer:
                flush(buffer)
                buffer, buffer_len = [], 0
            buffer.append(text)
            buffer_len += len(text) + 2

        if buffer:
            flush(buffer)

    return chunks
