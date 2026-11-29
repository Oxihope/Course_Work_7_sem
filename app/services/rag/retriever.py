from __future__ import annotations

import logging
from pathlib import Path

from app.models.domain import ApiSpec, EndpointSpec
from app.services.rag.chunker import Chunk, chunk_file
from app.services.rag.embeddings import EmbeddingProvider
from app.services.rag.vector_store import RetrievedChunk, VectorStore

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {".md", ".markdown", ".txt"}


class Retriever:
    def __init__(
        self,
        embeddings: EmbeddingProvider,
        store: VectorStore,
        top_k: int = 3,
    ) -> None:
        self.embeddings = embeddings
        self.store = store
        self.top_k = top_k

    def retrieve(
        self,
        endpoint: EndpointSpec,
        api_spec: ApiSpec,
        top_k: int | None = None,
    ) -> list[RetrievedChunk]:
        if self.store.count() == 0:
            return []
        query = build_query(endpoint, api_spec)
        vector = self.embeddings.embed([query])[0]
        return self.store.query(vector, top_k=top_k or self.top_k)

    def ingest_path(self, path: str | Path, reset: bool = False) -> int:
        docs_path = Path(path)
        if not docs_path.exists():
            raise ValueError(f"Documentation path not found: {docs_path}")
        if reset:
            self.store.reset()

        files = [docs_path] if docs_path.is_file() else sorted(docs_path.rglob("*"))
        chunks: list[Chunk] = []
        for file_path in files:
            if not file_path.is_file() or file_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
                continue
            chunks.extend(chunk_file(file_path))

        if not chunks:
            logger.warning("No supported documents found in %s", docs_path)
            return 0

        batch_size = 32
        for start in range(0, len(chunks), batch_size):
            batch = chunks[start : start + batch_size]
            vectors = self.embeddings.embed([chunk.text for chunk in batch])
            self.store.add(batch, vectors)

        logger.info("Ingested %s chunks from %s", len(chunks), docs_path)
        return len(chunks)


def build_query(endpoint: EndpointSpec, api_spec: ApiSpec) -> str:
    parts = [f"{endpoint.method} {endpoint.path}"]
    if endpoint.summary:
        parts.append(f"Назначение: {endpoint.summary}")
    if endpoint.description:
        parts.append(endpoint.description)
    if endpoint.parameters:
        parameters = ", ".join(
            f"{parameter.name} ({parameter.annotation}, {parameter.location.value})"
            for parameter in endpoint.parameters
        )
        parts.append(f"Параметры: {parameters}")
    if endpoint.request_model:
        parts.append(f"Модель запроса: {_model_summary(endpoint.request_model, api_spec)}")
    if endpoint.response_model:
        parts.append(f"Модель ответа: {_model_summary(endpoint.response_model, api_spec)}")
    return "\n".join(parts)


def _model_summary(model_name: str, api_spec: ApiSpec) -> str:
    model = api_spec.models.get(model_name)
    if model is None:
        return model_name
    fields = ", ".join(f"{field.name}: {field.annotation}" for field in model.fields)
    return f"{model_name} ({fields})"
