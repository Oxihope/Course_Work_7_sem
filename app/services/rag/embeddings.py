"""Embedding providers.

`sentence_transformers` is imported lazily so that tests and environments
without the heavy model dependency can still use the hashing provider.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
from typing import Protocol

from app.core.config import Settings

logger = logging.getLogger(__name__)


class EmbeddingProvider(Protocol):
    dimension: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashingEmbeddings:
    """Deterministic, dependency-free embeddings for tests and offline mode."""

    def __init__(self, dimension: int = 256) -> None:
        self.dimension = dimension

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]

    def _embed_one(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        for token in re.findall(r"\w+", text.lower(), flags=re.UNICODE):
            digest = int(hashlib.md5(token.encode("utf-8")).hexdigest(), 16)
            vector[digest % self.dimension] += 1.0
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            return vector
        return [value / norm for value in vector]


class SentenceTransformerEmbeddings:
    def __init__(self, model_name: str, batch_size: int = 32) -> None:
        self.model_name = model_name
        self.batch_size = batch_size
        self._model = None
        self._dimension: int | None = None

    @property
    def dimension(self) -> int:
        self._ensure_model()
        return self._dimension or 384

    def _ensure_model(self) -> None:
        if self._model is not None:
            return
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:  # pragma: no cover - depends on environment
            raise RuntimeError(
                "sentence-transformers is not installed. "
                "Install requirements.txt or set DOCFORGE_EMBEDDING_PROVIDER=hashing."
            ) from exc
        logger.info("Loading embedding model %s", self.model_name)
        self._model = SentenceTransformer(self.model_name)
        self._dimension = int(self._model.get_sentence_embedding_dimension() or 384)

    def embed(self, texts: list[str]) -> list[list[float]]:
        self._ensure_model()
        vectors = self._model.encode(  # type: ignore[union-attr]
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return [vector.tolist() for vector in vectors]


def build_embeddings(settings: Settings) -> EmbeddingProvider:
    if settings.embedding_provider == "hashing":
        logger.info("Using hashing embeddings (dimension=%s)", settings.hashing_dimension)
        return HashingEmbeddings(settings.hashing_dimension)
    return SentenceTransformerEmbeddings(
        model_name=settings.embedding_model,
        batch_size=settings.embedding_batch_size,
    )
