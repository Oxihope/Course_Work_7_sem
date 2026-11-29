from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Chunk:
    id: str
    text: str
    source: str
    heading: str | None
    index: int


_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")


def chunk_markdown(
    text: str,
    source: str,
    max_chars: int = 800,
    overlap: int = 100,
) -> list[Chunk]:
    """Split Markdown/text into overlapping chunks suitable for embeddings."""

    sections: list[tuple[str | None, str]] = []
    current_heading: str | None = None
    current_lines: list[str] = []

    for line in text.splitlines():
        match = _HEADING_RE.match(line.strip())
        if match:
            if current_lines or current_heading:
                sections.append((current_heading, "\n".join(current_lines).strip()))
            current_heading = line.strip()
            current_lines = []
        else:
            current_lines.append(line)

    if current_lines or current_heading:
        sections.append((current_heading, "\n".join(current_lines).strip()))

    if not sections:
        sections = [(None, text.strip())]

    chunks: list[Chunk] = []
    index = 0
    for heading, body in sections:
        block = f"{heading}\n\n{body}".strip() if heading else body.strip()
        if not block:
            continue
        if len(block) <= max_chars:
            chunks.append(_make_chunk(block, source, heading, index))
            index += 1
            continue

        paragraphs = [part.strip() for part in re.split(r"\n\s*\n", body) if part.strip()]
        buffer = heading or ""
        for paragraph in paragraphs:
            candidate = f"{buffer}\n\n{paragraph}".strip() if buffer else paragraph
            if len(candidate) <= max_chars:
                buffer = candidate
                continue
            if buffer:
                chunks.append(_make_chunk(buffer, source, heading, index))
                index += 1
            if len(paragraph) <= max_chars:
                buffer = paragraph
            else:
                for piece in _hard_split(paragraph, max_chars, overlap):
                    chunks.append(_make_chunk(piece, source, heading, index))
                    index += 1
                buffer = ""
        if buffer:
            chunks.append(_make_chunk(buffer, source, heading, index))
            index += 1

    return chunks


def chunk_file(path: str | Path, max_chars: int = 800, overlap: int = 100) -> list[Chunk]:
    file_path = Path(path)
    text = file_path.read_text(encoding="utf-8")
    return chunk_markdown(text, source=str(file_path), max_chars=max_chars, overlap=overlap)


def _hard_split(text: str, max_chars: int, overlap: int) -> list[str]:
    pieces: list[str] = []
    start = 0
    step = max(1, max_chars - overlap)
    while start < len(text):
        pieces.append(text[start : start + max_chars].strip())
        if start + max_chars >= len(text):
            break
        start += step
    return [piece for piece in pieces if piece]


def _make_chunk(text: str, source: str, heading: str | None, index: int) -> Chunk:
    digest = hashlib.sha1(f"{source}:{index}:{text[:80]}".encode("utf-8")).hexdigest()[:16]
    return Chunk(
        id=f"{Path(source).stem}-{index}-{digest}",
        text=text,
        source=source,
        heading=heading,
        index=index,
    )
