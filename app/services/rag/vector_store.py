"""Vector store abstractions and implementations."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Protocol

from app.core.config import Settings
from app.services.rag.chunker import Chunk

logger = logging.getLogger(__name__)


@dataclass
class RetrievedChunk:
    text: str
    source: str
    heading: str | None = None
    score: float | None = None


class VectorStore(Protocol):
    def add(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None: ...

    def query(self, embedding: list[float], top_k: int = 3) -> list[RetrievedChunk]: ...

    def count(self) -> int: ...

    def reset(self) -> None: ...


class InMemoryVectorStore:
    def __init__(self) -> None:
        self._items: list[tuple[Chunk, list[float]]] = []

    def add(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings must have the same length")
        self._items.extend(zip(chunks, embeddings))

    def query(self, embedding: list[float], top_k: int = 3) -> list[RetrievedChunk]:
        if not self._items:
            return []
        scored = [
            (self._cosine(embedding, vector), chunk)
            for chunk, vector in self._items
        ]
        scored.sort(key=lambda item: item[0], reverse=True)
        return [
            RetrievedChunk(
                text=chunk.text,
                source=chunk.source,
                heading=chunk.heading,
                score=round(score, 4),
            )
            for score, chunk in scored[:top_k]
        ]

    def count(self) -> int:
        return len(self._items)

    def reset(self) -> None:
        self._items.clear()

    @staticmethod
    def _cosine(a: list[float], b: list[float]) -> float:
        if not a or not b:
            return 0.0
        numerator = sum(x * y for x, y in zip(a, b))
        norm_a = math.sqrt(sum(x * x for x in a))
        norm_b = math.sqrt(sum(y * y for y in b))
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return numerator / (norm_a * norm_b)


class ChromaVectorStore:
    def __init__(self, persist_dir: str, collection_name: str = "reference_docs") -> None:
        self.persist_dir = persist_dir
        self.collection_name = collection_name
        self._client = None
        self._collection = None

    def _ensure_collection(self):
        if self._collection is not None:
            return self._collection
        try:
            import chromadb
        except ImportError as exc:  # pragma: no cover - depends on environment
            raise RuntimeError(
                "chromadb is not installed. Install requirements.txt or "
                "set DOCFORGE_VECTOR_STORE=memory."
            ) from exc

        from pathlib import Path

        Path(self.persist_dir).mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(path=self.persist_dir)
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        return self._collection

    def add(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
        if not chunks:
            return
        collection = self._ensure_collection()
        collection.add(
            ids=[chunk.id for chunk in chunks],
            documents=[chunk.text for chunk in chunks],
            embeddings=embeddings,
            metadatas=[
                {
                    "source": chunk.source,
                    "heading": chunk.heading or "",
                    "index": chunk.index,
                }
                for chunk in chunks
            ],
        )

    def query(self, embedding: list[float], top_k: int = 3) -> list[RetrievedChunk]:
        collection = self._ensure_collection()
        total = collection.count()
        if total == 0:
            return []
        result = collection.query(
            query_embeddings=[embedding],
            n_results=min(top_k, total),
            include=["documents", "metadatas", "distances"],
        )
        documents = (result.get("documents") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]
        retrieved: list[RetrievedChunk] = []
        for document, metadata, distance in zip(documents, metadatas, distances):
            metadata = metadata or {}
            retrieved.append(
                RetrievedChunk(
                    text=document,
                    source=str(metadata.get("source", "")),
                    heading=str(metadata.get("heading") or None),
                    score=round(1.0 - float(distance), 4) if distance is not None else None,
                )
            )
        return retrieved

    def count(self) -> int:
        return int(self._ensure_collection().count())

    def reset(self) -> None:
        collection = self._ensure_collection()
        client = self._client
        if client is not None:
            client.delete_collection(self.collection_name)
        self._collection = None
        collection = self._ensure_collection()
        logger.info("Chroma collection reset: %s", collection.name)


def build_vector_store(settings: Settings) -> VectorStore:
    if settings.vector_store == "memory":
        logger.info("Using in-memory vector store")
        return InMemoryVectorStore()
    return ChromaVectorStore(
        persist_dir=str(settings.chroma_dir),
        collection_name=settings.collection_name,
    )
