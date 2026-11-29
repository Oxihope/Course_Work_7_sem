from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class GenerateRequest(BaseModel):
    source_path: str = "examples/sample_api"
    endpoint_ids: list[str] | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)
    max_retries: int | None = Field(default=None, ge=0, le=5)


class ActualizeRequest(GenerateRequest):
    previous_run_id: str | None = None


class IngestRequest(BaseModel):
    docs_path: str = "knowledge/reference_docs"
    reset: bool = True


class DirectoryListResponse(BaseModel):
    root: str
    directories: list[str]


class HealthResponse(BaseModel):
    status: str
    app: str
    version: str
    llm_provider: str
    llm_model: str
    embedding_provider: str
    vector_store: str
    chunks: int
    rules: int


class RunSummary(BaseModel):
    run_id: str
    operation: str | None = None
    source_path: str | None = None
    git_commit: str | None = None
    git_branch: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_sec: float | None = None
    endpoints_total: int = 0
    generated: int = 0
    needs_review: int = 0
    failed: int = 0
    unchanged: int = 0
