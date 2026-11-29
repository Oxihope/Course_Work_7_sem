from __future__ import annotations

import shutil
from pathlib import Path

from app.core.config import PROJECT_ROOT
from app.services.llm.base import LLMRequest

SAMPLE = PROJECT_ROOT / "examples" / "sample_api"


class BadLLM:
    async def generate(self, request: LLMRequest) -> str:
        return f"### {request.endpoint.method} {request.endpoint.path}\n\nКоротко."


async def test_generate_with_stub(services, settings) -> None:
    report = await services.orchestrator.generate(str(SAMPLE))

    assert report.generated == 5
    assert report.needs_review == 0
    assert report.failed == 0
    assert Path(report.artifacts["markdown"]).exists()
    assert Path(report.artifacts["openapi"]).exists()
    markdown = Path(report.artifacts["markdown"]).read_text(encoding="utf-8")
    assert "### POST /users" in markdown
    assert "UserCreate" in markdown


async def test_bad_llm_marks_needs_review(services) -> None:
    services.orchestrator.llm = BadLLM()
    report = await services.orchestrator.generate(str(SAMPLE))

    assert report.needs_review >= 1
    assert any(result.status == "needs_review" for result in report.endpoint_results)


async def test_actualize_detects_added_endpoint(services, settings, tmp_path: Path) -> None:
    settings.allowed_source_root = tmp_path
    repo = tmp_path / "repo"
    shutil.copytree(SAMPLE, repo)

    first = await services.orchestrator.generate(str(repo))
    assert first.generated == 5

    main_file = repo / "main.py"
    main_file.write_text(
        main_file.read_text(encoding="utf-8")
        + '\n\n@app.get("/extra")\nasync def extra() -> dict:\n    """Дополнительный эндпоинт."""\n    return {"ok": True}\n',
        encoding="utf-8",
    )

    second = await services.orchestrator.actualize(str(repo), previous_run_id=first.run_id)
    assert second.diff is not None
    assert {entry.endpoint_id for entry in second.diff.added} == {"GET /extra"}
    assert second.unchanged >= 4


async def test_ingest_documents(services, settings) -> None:
    report = await services.orchestrator.ingest(
        str(settings.knowledge_dir / "reference_docs"),
        reset=True,
    )
    assert report.chunks > 0
    assert services.retriever.store.count() == report.chunks
