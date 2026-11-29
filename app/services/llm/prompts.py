from __future__ import annotations

import json
from pathlib import Path

from app.core.config import Settings
from app.models.domain import ApiSpec, EndpointSpec
from app.models.reports import VerificationIssue
from app.services.llm.base import LLMProvider, LLMRequest
from app.services.llm.openai_compatible import OpenAICompatibleLLM
from app.services.llm.stub import StubLLM
from app.services.rag.vector_store import RetrievedChunk


class PromptRepository:
    def __init__(self, knowledge_dir: Path) -> None:
        self.knowledge_dir = knowledge_dir
        self.system = self._read("system.md") + self._ontology_summary()
        self.generate = self._read("generate.md")
        self.repair = self._read("repair.md")

    def _read(self, name: str) -> str:
        path = self.knowledge_dir / "prompts" / name
        if not path.exists():
            raise FileNotFoundError(f"Prompt file not found: {path}")
        return path.read_text(encoding="utf-8")

    def _ontology_summary(self) -> str:
        path = self.knowledge_dir / "ontology" / "api_ontology.json"
        if not path.exists():
            return ""
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ""
        classes = ", ".join(payload.get("classes", {}).keys())
        relations = ", ".join(
            relation.get("name", "") for relation in payload.get("relations", [])
        )
        if not classes and not relations:
            return ""
        return (
            "\n\nОнтология API (схема понятий): "
            f"классы — {classes}; связи — {relations}."
        )


def format_context(chunks: list[RetrievedChunk]) -> str:
    if not chunks:
        return "Релевантные примеры документации не найдены."
    blocks: list[str] = []
    for index, chunk in enumerate(chunks, start=1):
        header = f"[{index}] {chunk.source}"
        if chunk.heading:
            header += f" — {chunk.heading}"
        blocks.append(f"{header}\n{chunk.text}")
    return "\n\n---\n\n".join(blocks)


def format_issues(issues: list[VerificationIssue]) -> str:
    if not issues:
        return "Ошибок нет."
    return "\n".join(
        f"- [{issue.severity.value}] {issue.rule_id}: {issue.message}" for issue in issues
    )


def build_generation_request(
    prompts: PromptRepository,
    endpoint: EndpointSpec,
    api_spec: ApiSpec,
    context: list[RetrievedChunk],
    attempt: int = 0,
) -> LLMRequest:
    endpoint_json = endpoint.model_dump_json(indent=2)
    context_text = format_context(context)
    user = prompts.generate.replace("{{ENDPOINT_JSON}}", endpoint_json).replace(
        "{{CONTEXT}}", context_text
    )
    return LLMRequest(
        system=prompts.system,
        user=user,
        endpoint=endpoint,
        api_spec=api_spec,
        attempt=attempt,
    )


def build_repair_request(
    prompts: PromptRepository,
    endpoint: EndpointSpec,
    api_spec: ApiSpec,
    context: list[RetrievedChunk],
    issues: list[VerificationIssue],
    attempt: int,
) -> LLMRequest:
    endpoint_json = endpoint.model_dump_json(indent=2)
    user = (
        prompts.repair.replace("{{ENDPOINT_JSON}}", endpoint_json)
        .replace("{{CONTEXT}}", format_context(context))
        .replace("{{ISSUES}}", format_issues(issues))
    )
    return LLMRequest(
        system=prompts.system,
        user=user,
        endpoint=endpoint,
        api_spec=api_spec,
        attempt=attempt,
    )


def build_llm(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "stub":
        return StubLLM()
    return OpenAICompatibleLLM(settings)
