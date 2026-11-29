from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import Settings
from app.models.domain import ApiSpec, EndpointSpec
from app.models.reports import (
    EndpointResult,
    GenerationReport,
    IngestReport,
    SourceReference,
)
from app.services.actualization.diff import diff_specs
from app.services.artifacts.store import ArtifactStore, RunPaths
from app.services.git_service import GitInfo, GitService
from app.services.llm.base import LLMError, LLMProvider
from app.services.llm.prompts import (
    PromptRepository,
    build_generation_request,
    build_repair_request,
)
from app.services.parser.ast_parser import AstParser
from app.services.rag.retriever import Retriever
from app.services.verification.verifier import Verifier

logger = logging.getLogger(__name__)


class DocumentationOrchestrator:
    def __init__(
        self,
        settings: Settings,
        parser: AstParser,
        retriever: Retriever,
        llm: LLMProvider,
        verifier: Verifier,
        artifacts: ArtifactStore,
        git: GitService,
        prompts: PromptRepository,
    ) -> None:
        self.settings = settings
        self.parser = parser
        self.retriever = retriever
        self.llm = llm
        self.verifier = verifier
        self.artifacts = artifacts
        self.git = git
        self.prompts = prompts

    async def generate(
        self,
        source_path: str,
        endpoint_ids: list[str] | None = None,
        top_k: int | None = None,
        max_retries: int | None = None,
    ) -> GenerationReport:
        started_at = datetime.now(timezone.utc)
        started = time.perf_counter()
        path = self._resolve_source_path(source_path)
        git_info = self.git.get_info(path)
        spec = await asyncio.to_thread(self.parser.parse_repo, path)
        warnings = list(spec.warnings)
        endpoints = self._filter_endpoints(spec.endpoints, endpoint_ids, warnings)

        run = self.artifacts.create_run()
        results = await self._generate_many(
            endpoints, spec, top_k=top_k, max_retries=max_retries
        )

        return self._persist(
            run=run,
            spec=spec,
            results=results,
            started_at=started_at,
            started=started,
            source_path=str(path),
            git_info=git_info,
            warnings=warnings,
            operation="generate",
            previous_run_id=None,
            top_k=top_k if top_k is not None else self.settings.top_k,
            max_retries=max_retries if max_retries is not None else self.settings.max_retries,
        )

    async def actualize(
        self,
        source_path: str,
        previous_run_id: str | None = None,
        endpoint_ids: list[str] | None = None,
        top_k: int | None = None,
        max_retries: int | None = None,
    ) -> GenerationReport:
        started_at = datetime.now(timezone.utc)
        started = time.perf_counter()
        path = self._resolve_source_path(source_path)

        previous_id = previous_run_id or self.artifacts.get_latest_run_id()
        if not previous_id:
            logger.info("No previous run found, falling back to full generation")
            return await self.generate(
                str(path),
                endpoint_ids=endpoint_ids,
                top_k=top_k,
                max_retries=max_retries,
            )

        try:
            old_spec = self.artifacts.load_api_spec(previous_id)
            old_run = self.artifacts.get_run_paths(previous_id)
        except (FileNotFoundError, ValueError) as exc:
            logger.warning("Cannot load previous run %s: %s", previous_id, exc)
            report = await self.generate(
                str(path),
                endpoint_ids=endpoint_ids,
                top_k=top_k,
                max_retries=max_retries,
            )
            report.warnings.append(f"Previous run {previous_id} is unavailable; full generation was performed")
            return report

        old_commit = self._read_old_commit(old_run)
        git_info = self.git.get_info(path, since_commit=old_commit)
        spec = await asyncio.to_thread(self.parser.parse_repo, path)
        warnings = list(spec.warnings)
        endpoints = self._filter_endpoints(spec.endpoints, endpoint_ids, warnings)
        diff = diff_specs(old_spec, spec)
        unchanged_ids = {entry.endpoint_id for entry in diff.unchanged}

        to_generate = [endpoint for endpoint in endpoints if endpoint.id not in unchanged_ids]
        generated_results = await self._generate_many(
            to_generate, spec, top_k=top_k, max_retries=max_retries
        )
        result_map = {result.endpoint_id: result for result in generated_results}

        for endpoint in endpoints:
            if endpoint.id in unchanged_ids and endpoint.id not in result_map:
                old_text = self.artifacts.load_endpoint_doc(old_run, endpoint)
                if old_text is not None:
                    result_map[endpoint.id] = EndpointResult(
                        endpoint_id=endpoint.id,
                        status="unchanged",
                        attempts=0,
                        text=old_text,
                    )

        results = [result_map[endpoint.id] for endpoint in endpoints if endpoint.id in result_map]
        run = self.artifacts.create_run()
        return self._persist(
            run=run,
            spec=spec,
            results=results,
            started_at=started_at,
            started=started,
            source_path=str(path),
            git_info=git_info,
            warnings=warnings,
            operation="actualize",
            previous_run_id=previous_id,
            diff=diff,
            top_k=top_k if top_k is not None else self.settings.top_k,
            max_retries=max_retries if max_retries is not None else self.settings.max_retries,
        )

    async def ingest(self, docs_path: str, reset: bool = True) -> IngestReport:
        path = self._resolve_docs_path(docs_path)
        chunks = await asyncio.to_thread(self.retriever.ingest_path, path, reset)
        return IngestReport(docs_path=str(path), chunks=chunks, reset=reset)

    async def _generate_many(
        self,
        endpoints: list[EndpointSpec],
        api_spec: ApiSpec,
        top_k: int | None = None,
        max_retries: int | None = None,
    ) -> list[EndpointResult]:
        if not endpoints:
            return []
        semaphore = asyncio.Semaphore(max(1, self.settings.max_concurrency))
        effective_top_k = top_k if top_k is not None else self.settings.top_k
        effective_retries = max_retries if max_retries is not None else self.settings.max_retries

        async def run_one(endpoint: EndpointSpec) -> EndpointResult:
            async with semaphore:
                return await self._generate_one(
                    endpoint,
                    api_spec,
                    top_k=effective_top_k,
                    max_retries=effective_retries,
                )

        return list(await asyncio.gather(*(run_one(endpoint) for endpoint in endpoints)))

    async def _generate_one(
        self,
        endpoint: EndpointSpec,
        api_spec: ApiSpec,
        top_k: int,
        max_retries: int,
    ) -> EndpointResult:
        try:
            context = await asyncio.to_thread(
                self.retriever.retrieve,
                endpoint,
                api_spec,
                top_k,
            )
        except Exception as exc:  # pragma: no cover - retriever errors are environment-specific
            logger.exception("Retrieval failed for %s", endpoint.id)
            return EndpointResult(
                endpoint_id=endpoint.id,
                status="failed",
                error=f"Retrieval failed: {exc}",
            )

        sources = [
            SourceReference(source=chunk.source, heading=chunk.heading, score=chunk.score)
            for chunk in context
        ]
        issues = []
        text: str | None = None

        for attempt in range(max_retries + 1):
            if attempt == 0:
                request = build_generation_request(
                    self.prompts, endpoint, api_spec, context, attempt=attempt
                )
            else:
                request = build_repair_request(
                    self.prompts,
                    endpoint,
                    api_spec,
                    context,
                    issues,
                    attempt=attempt,
                )

            try:
                text = await self.llm.generate(request)
            except LLMError as exc:
                logger.warning("LLM failed for %s: %s", endpoint.id, exc)
                return EndpointResult(
                    endpoint_id=endpoint.id,
                    status="failed",
                    attempts=attempt + 1,
                    issues=issues,
                    sources=sources,
                    error=str(exc),
                )
            except Exception as exc:  # pragma: no cover - defensive
                logger.exception("Unexpected LLM error for %s", endpoint.id)
                return EndpointResult(
                    endpoint_id=endpoint.id,
                    status="failed",
                    attempts=attempt + 1,
                    issues=issues,
                    sources=sources,
                    error=str(exc),
                )

            verification = self.verifier.verify(text, endpoint, api_spec)
            if verification.passed:
                return EndpointResult(
                    endpoint_id=endpoint.id,
                    status="generated",
                    attempts=attempt + 1,
                    text=text,
                    issues=verification.issues,
                    sources=sources,
                )
            issues = verification.issues

        return EndpointResult(
            endpoint_id=endpoint.id,
            status="needs_review",
            attempts=max_retries + 1,
            text=text,
            issues=issues,
            sources=sources,
        )

    def _persist(
        self,
        run: RunPaths,
        spec: ApiSpec,
        results: list[EndpointResult],
        started_at: datetime,
        started: float,
        source_path: str,
        git_info: GitInfo,
        warnings: list[str],
        operation: str,
        previous_run_id: str | None,
        top_k: int,
        max_retries: int,
        diff=None,
    ) -> GenerationReport:
        result_by_id = {result.endpoint_id: result for result in results}
        for endpoint in spec.endpoints:
            result = result_by_id.get(endpoint.id)
            if result is not None:
                self.artifacts.save_endpoint_doc(run, endpoint, result.text)

        markdown_path = self.artifacts.build_markdown(run, spec)
        openapi_path = self.artifacts.save_openapi(run, spec)
        self.artifacts.save_api_spec(run, spec)

        if git_info.error:
            warnings.append(git_info.error)

        finished_at = datetime.now(timezone.utc)
        duration = round(time.perf_counter() - started, 3)
        report = GenerationReport(
            run_id=run.run_id,
            source_path=source_path,
            git_commit=git_info.commit,
            git_branch=git_info.branch,
            started_at=started_at,
            finished_at=finished_at,
            duration_sec=duration,
            endpoints_total=len(results),
            generated=sum(1 for result in results if result.status == "generated"),
            needs_review=sum(1 for result in results if result.status == "needs_review"),
            failed=sum(1 for result in results if result.status == "failed"),
            unchanged=(
                sum(1 for result in results if result.status == "unchanged")
                if diff is not None
                else 0
            ),
            endpoint_results=results,
            diff=diff,
            artifacts={
                "markdown": str(markdown_path),
                "openapi": str(openapi_path),
                "api_spec": str(run.spec_path),
                "report": str(run.report_path),
            },
            warnings=warnings,
        )

        self.artifacts.save_report(run, report)
        self.artifacts.save_run_metadata(
            run,
            {
                "run_id": run.run_id,
                "operation": operation,
                "previous_run_id": previous_run_id,
                "source_path": source_path,
                "git_commit": git_info.commit,
                "git_branch": git_info.branch,
                "git_changed_files": git_info.changed_files or [],
                "started_at": started_at.isoformat(),
                "finished_at": finished_at.isoformat(),
                "duration_sec": duration,
                "endpoints_total": report.endpoints_total,
                "generated": report.generated,
                "needs_review": report.needs_review,
                "failed": report.failed,
                "unchanged": report.unchanged,
                "warnings": warnings,
                "settings": {
                    "llm_provider": self.settings.llm_provider,
                    "llm_model": self.settings.llm_model,
                    "embedding_provider": self.settings.embedding_provider,
                    "embedding_model": self.settings.embedding_model,
                    "vector_store": self.settings.vector_store,
                    "top_k": top_k,
                    "max_retries": max_retries,
                },
            },
        )
        self.artifacts.update_latest(run.run_id)
        return report

    def _resolve_source_path(self, source_path: str) -> Path:
        path = Path(source_path).expanduser()
        if not path.is_absolute():
            path = self.settings.project_root / path
        path = path.resolve()

        if not path.exists():
            raise ValueError(f"Source path does not exist: {path}")
        if not path.is_dir():
            raise ValueError(f"Source path is not a directory: {path}")

        allowed = self.settings.allowed_source_root.resolve()
        if not path.is_relative_to(allowed):
            raise ValueError(
                f"Source path must be inside the allowed root: {allowed}"
            )
        return path

    def _resolve_docs_path(self, docs_path: str) -> Path:
        path = Path(docs_path).expanduser()
        if not path.is_absolute():
            path = self.settings.project_root / path
        path = path.resolve()
        if not path.exists():
            raise ValueError(f"Documentation path does not exist: {path}")
        return path

    @staticmethod
    def _filter_endpoints(
        endpoints: list[EndpointSpec],
        endpoint_ids: list[str] | None,
        warnings: list[str],
    ) -> list[EndpointSpec]:
        if not endpoint_ids:
            return endpoints
        selected = [endpoint for endpoint in endpoints if endpoint.id in set(endpoint_ids)]
        if not selected:
            warnings.append("None of the requested endpoint IDs were found")
        return selected

    @staticmethod
    def _read_old_commit(run: RunPaths) -> str | None:
        if not run.run_json_path.exists():
            return None
        try:
            payload = json.loads(run.run_json_path.read_text(encoding="utf-8"))
        except ValueError:
            return None
        return payload.get("git_commit")
