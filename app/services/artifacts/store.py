from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import Settings
from app.models.domain import ApiSpec, EndpointSpec
from app.models.reports import GenerationReport
from app.services.artifacts.openapi_builder import build_openapi


@dataclass
class RunPaths:
    run_id: str
    root: Path
    docs_dir: Path
    spec_path: Path
    markdown_path: Path
    openapi_path: Path
    report_path: Path
    run_json_path: Path


class ArtifactStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.base_dir = settings.storage_dir / "artifacts"
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def create_run(self) -> RunPaths:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        run_id = f"{stamp}_{uuid.uuid4().hex[:6]}"
        root = self.base_dir / run_id
        docs_dir = root / "docs"
        docs_dir.mkdir(parents=True, exist_ok=False)
        return RunPaths(
            run_id=run_id,
            root=root,
            docs_dir=docs_dir,
            spec_path=root / "api_spec.json",
            markdown_path=root / "api.md",
            openapi_path=root / "openapi.json",
            report_path=root / "report.json",
            run_json_path=root / "run.json",
        )

    def get_run_paths(self, run_id: str) -> RunPaths:
        root = self.base_dir / run_id
        if not root.exists():
            raise FileNotFoundError(f"Run not found: {run_id}")
        docs_dir = root / "docs"
        docs_dir.mkdir(parents=True, exist_ok=True)
        return RunPaths(
            run_id=run_id,
            root=root,
            docs_dir=docs_dir,
            spec_path=root / "api_spec.json",
            markdown_path=root / "api.md",
            openapi_path=root / "openapi.json",
            report_path=root / "report.json",
            run_json_path=root / "run.json",
        )

    def save_api_spec(self, run: RunPaths, spec: ApiSpec) -> None:
        self._write_json(run.spec_path, spec.model_dump(mode="json"))

    def load_api_spec(self, run_id: str) -> ApiSpec:
        run = self.get_run_paths(run_id)
        if not run.spec_path.exists():
            raise FileNotFoundError(f"api_spec.json not found for run {run_id}")
        return ApiSpec.model_validate(self._read_json(run.spec_path))

    def save_endpoint_doc(self, run: RunPaths, endpoint: EndpointSpec, text: str | None) -> None:
        if text is None:
            return
        path = self.endpoint_doc_path(run, endpoint)
        path.write_text(text, encoding="utf-8")

    def load_endpoint_doc(self, run: RunPaths, endpoint: EndpointSpec) -> str | None:
        path = self.endpoint_doc_path(run, endpoint)
        if not path.exists():
            return None
        return path.read_text(encoding="utf-8")

    def endpoint_doc_path(self, run: RunPaths, endpoint: EndpointSpec) -> Path:
        return run.docs_dir / f"{slugify_endpoint(endpoint)}.md"

    def build_markdown(self, run: RunPaths, spec: ApiSpec) -> Path:
        parts = [
            "# Документация API",
            "",
            "<!-- Сгенерировано DocForge -->",
            "",
        ]
        for endpoint in spec.endpoints:
            path = self.endpoint_doc_path(run, endpoint)
            if path.exists():
                parts.append(path.read_text(encoding="utf-8").strip())
                parts.append("")
        run.markdown_path.write_text("\n".join(parts).strip() + "\n", encoding="utf-8")
        return run.markdown_path

    def save_openapi(self, run: RunPaths, spec: ApiSpec) -> Path:
        payload = build_openapi(spec)
        self._write_json(run.openapi_path, payload)
        return run.openapi_path

    def save_report(self, run: RunPaths, report: GenerationReport) -> None:
        self._write_json(run.report_path, report.model_dump(mode="json"))

    def load_report(self, run_id: str) -> GenerationReport:
        run = self.get_run_paths(run_id)
        if not run.report_path.exists():
            raise FileNotFoundError(f"report.json not found for run {run_id}")
        return GenerationReport.model_validate(self._read_json(run.report_path))

    def save_run_metadata(self, run: RunPaths, payload: dict) -> None:
        self._write_json(run.run_json_path, payload)

    def update_latest(self, run_id: str) -> None:
        self._write_json(self.base_dir / "latest.json", {"run_id": run_id})

    def get_latest_run_id(self) -> str | None:
        latest = self.base_dir / "latest.json"
        if latest.exists():
            try:
                return str(self._read_json(latest)["run_id"])
            except (KeyError, ValueError):
                pass
        runs = self.list_runs()
        return runs[0]["run_id"] if runs else None

    def list_runs(self) -> list[dict]:
        runs: list[dict] = []
        for path in self.base_dir.iterdir():
            if not path.is_dir():
                continue
            metadata_path = path / "run.json"
            if not metadata_path.exists():
                continue
            try:
                metadata = self._read_json(metadata_path)
            except ValueError:
                continue
            metadata.setdefault("run_id", path.name)
            runs.append(metadata)
        runs.sort(key=lambda item: item.get("started_at", ""), reverse=True)
        return runs

    def _write_json(self, path: Path, payload: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @staticmethod
    def _read_json(path: Path) -> dict:
        return json.loads(path.read_text(encoding="utf-8"))


def slugify_endpoint(endpoint: EndpointSpec) -> str:
    raw = f"{endpoint.method.lower()}_{endpoint.path}"
    raw = raw.replace("{", "").replace("}", "")
    slug = re.sub(r"[^a-zA-Z0-9а-яА-Я_]+", "_", raw).strip("_").lower()
    return slug or "endpoint"
