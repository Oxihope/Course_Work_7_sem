from __future__ import annotations

import logging
import os
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from app import __version__
from app.api.schemas import (
    ActualizeRequest,
    DirectoryListResponse,
    GenerateRequest,
    HealthResponse,
    IngestRequest,
    RunSummary,
)
from app.core.dependencies import Services, get_services
from app.models.reports import GenerationReport, IngestReport
from app.services.parser.ast_parser import SKIP_DIRS

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1")


@router.get("/health", response_model=HealthResponse)
async def health(services: Services = Depends(get_services)) -> HealthResponse:
    try:
        chunks = services.retriever.store.count()
    except Exception:  # pragma: no cover - vector store may be unavailable
        chunks = -1
    return HealthResponse(
        status="ok",
        app=services.settings.app_name,
        version=__version__,
        llm_provider=services.settings.llm_provider,
        llm_model=services.settings.llm_model,
        embedding_provider=services.settings.embedding_provider,
        vector_store=services.settings.vector_store,
        chunks=chunks,
        rules=len(services.verifier.engine.rules),
    )


@router.get("/directories", response_model=DirectoryListResponse)
async def list_directories(
    services: Services = Depends(get_services),
) -> DirectoryListResponse:
    root = services.settings.allowed_source_root.resolve()
    project = services.settings.project_root.resolve()
    if not root.exists():
        raise HTTPException(status_code=400, detail=f"Allowed source root does not exist: {root}")

    directories: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            name for name in dirnames if name not in SKIP_DIRS and not name.startswith(".")
        )
        current = Path(dirpath)
        has_python = any(name.endswith(".py") for name in filenames)
        if current == root or has_python:
            directories.append(current.relative_to(project).as_posix())
        if len(directories) >= 500:
            break

    return DirectoryListResponse(
        root=root.relative_to(project).as_posix(),
        directories=directories,
    )


@router.post("/generate", response_model=GenerationReport)
async def generate(
    request: GenerateRequest,
    services: Services = Depends(get_services),
) -> GenerationReport:
    try:
        return await services.orchestrator.generate(
            source_path=request.source_path,
            endpoint_ids=request.endpoint_ids,
            top_k=request.top_k,
            max_retries=request.max_retries,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # pragma: no cover - unexpected environment errors
        logger.exception("Generation failed")
        raise HTTPException(status_code=500, detail=f"Generation failed: {exc}") from exc


@router.post("/actualize", response_model=GenerationReport)
async def actualize(
    request: ActualizeRequest,
    services: Services = Depends(get_services),
) -> GenerationReport:
    try:
        return await services.orchestrator.actualize(
            source_path=request.source_path,
            previous_run_id=request.previous_run_id,
            endpoint_ids=request.endpoint_ids,
            top_k=request.top_k,
            max_retries=request.max_retries,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # pragma: no cover
        logger.exception("Actualization failed")
        raise HTTPException(status_code=500, detail=f"Actualization failed: {exc}") from exc


@router.post("/ingest", response_model=IngestReport)
async def ingest(
    request: IngestRequest,
    services: Services = Depends(get_services),
) -> IngestReport:
    try:
        return await services.orchestrator.ingest(request.docs_path, reset=request.reset)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # pragma: no cover
        logger.exception("Ingestion failed")
        raise HTTPException(status_code=500, detail=f"Ingestion failed: {exc}") from exc


@router.get("/runs", response_model=list[RunSummary])
async def list_runs(services: Services = Depends(get_services)) -> list[RunSummary]:
    summaries: list[RunSummary] = []
    for item in services.artifacts.list_runs():
        summaries.append(RunSummary.model_validate(item))
    return summaries


@router.get("/runs/{run_id}", response_model=GenerationReport)
async def get_run(run_id: str, services: Services = Depends(get_services)) -> GenerationReport:
    try:
        return services.artifacts.load_report(run_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/runs/{run_id}/markdown")
async def download_markdown(run_id: str, services: Services = Depends(get_services)) -> FileResponse:
    try:
        run = services.artifacts.get_run_paths(run_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not run.markdown_path.exists():
        raise HTTPException(status_code=404, detail="Markdown file not found")
    return FileResponse(run.markdown_path, media_type="text/markdown", filename=f"{run_id}.md")


@router.get("/runs/{run_id}/openapi")
async def download_openapi(run_id: str, services: Services = Depends(get_services)) -> FileResponse:
    try:
        run = services.artifacts.get_run_paths(run_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not run.openapi_path.exists():
        raise HTTPException(status_code=404, detail="OpenAPI file not found")
    return FileResponse(run.openapi_path, media_type="application/json", filename=f"{run_id}-openapi.json")


@router.get("/runs/{run_id}/api-spec")
async def download_api_spec(run_id: str, services: Services = Depends(get_services)) -> FileResponse:
    try:
        run = services.artifacts.get_run_paths(run_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not run.spec_path.exists():
        raise HTTPException(status_code=404, detail="api_spec.json not found")
    return FileResponse(run.spec_path, media_type="application/json", filename=f"{run_id}-api-spec.json")
