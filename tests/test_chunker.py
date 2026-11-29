from __future__ import annotations

from app.core.config import PROJECT_ROOT
from app.services.rag.chunker import chunk_markdown

REFERENCE = PROJECT_ROOT / "knowledge" / "reference_docs" / "users.md"


def test_chunker_splits_and_keeps_metadata() -> None:
    text = REFERENCE.read_text(encoding="utf-8")
    chunks = chunk_markdown(text, source=str(REFERENCE), max_chars=200, overlap=40)
    assert len(chunks) >= 2
    assert all(chunk.text for chunk in chunks)
    assert all(chunk.source == str(REFERENCE) for chunk in chunks)
    assert all(chunk.id for chunk in chunks)
