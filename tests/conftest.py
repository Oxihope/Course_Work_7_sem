from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import PROJECT_ROOT, Settings
from app.core.dependencies import build_services
from app.main import create_app

EXAMPLES = PROJECT_ROOT / "examples"


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(
        project_root=PROJECT_ROOT,
        storage_dir=tmp_path / "storage",
        knowledge_dir=PROJECT_ROOT / "knowledge",
        chroma_dir=tmp_path / "chroma",
        vector_store="memory",
        embedding_provider="hashing",
        llm_provider="stub",
        allowed_source_root=EXAMPLES,
        top_k=2,
        max_retries=1,
        max_concurrency=2,
    )


@pytest.fixture()
def services(settings: Settings):
    return build_services(settings)


@pytest.fixture()
def client(settings: Settings):
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client
