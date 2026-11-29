from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env."""

    app_name: str = "DocForge"
    app_version: str = "0.1.0"

    project_root: Path = PROJECT_ROOT
    storage_dir: Path = Path("storage")
    knowledge_dir: Path = Path("knowledge")
    chroma_dir: Path = Path("storage/chroma")

    vector_store: Literal["chroma", "memory"] = "chroma"
    collection_name: str = "reference_docs"

    embedding_provider: Literal["sentence_transformers", "hashing"] = "sentence_transformers"
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_batch_size: int = 32
    hashing_dimension: int = 256

    llm_provider: Literal["openai_compatible", "stub"] = "openai_compatible"
    llm_base_url: str = "https://opencode.ai/inference/go/openai/v1"
    llm_api_key: str | None = None
    llm_model: str = "gpt-5.6-luna"
    llm_temperature: float = 0.2
    llm_max_tokens: int = 2000
    llm_timeout: float = 90.0
    llm_max_attempts: int = 3

    top_k: int = 3
    max_retries: int = 2
    max_concurrency: int = 2
    max_file_size_kb: int = 512

    allowed_source_root: Path = Path("examples")
    log_level: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_prefix="DOCFORGE_",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def _resolve_paths(self) -> "Settings":
        for field_name in (
            "project_root",
            "storage_dir",
            "knowledge_dir",
            "chroma_dir",
            "allowed_source_root",
        ):
            value = getattr(self, field_name)
            if not value.is_absolute():
                value = (PROJECT_ROOT / value).resolve()
            setattr(self, field_name, value)
        return self


def get_settings() -> Settings:
    return Settings()
