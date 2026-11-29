from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from fastapi import Request

from app.core.config import Settings, get_settings
from app.services.artifacts.store import ArtifactStore
from app.services.git_service import GitService
from app.services.llm.base import LLMProvider
from app.services.llm.prompts import PromptRepository, build_llm
from app.services.orchestrator import DocumentationOrchestrator
from app.services.parser.ast_parser import AstParser
from app.services.rag.embeddings import EmbeddingProvider, build_embeddings
from app.services.rag.retriever import Retriever
from app.services.rag.vector_store import VectorStore, build_vector_store
from app.services.verification.rule_engine import RuleEngine
from app.services.verification.verifier import Verifier


@dataclass
class Services:
    settings: Settings
    parser: AstParser
    embeddings: EmbeddingProvider
    vector_store: VectorStore
    retriever: Retriever
    llm: LLMProvider
    verifier: Verifier
    artifacts: ArtifactStore
    git: GitService
    prompts: PromptRepository
    orchestrator: DocumentationOrchestrator


def build_services(settings: Settings) -> Services:
    parser = AstParser(max_file_size_kb=settings.max_file_size_kb)
    embeddings = build_embeddings(settings)
    vector_store = build_vector_store(settings)
    retriever = Retriever(embeddings, vector_store, top_k=settings.top_k)
    llm = build_llm(settings)
    rule_engine = RuleEngine.from_file(settings.knowledge_dir / "rules" / "verification_rules.yaml")
    verifier = Verifier(rule_engine)
    artifacts = ArtifactStore(settings)
    git = GitService()
    prompts = PromptRepository(settings.knowledge_dir)
    orchestrator = DocumentationOrchestrator(
        settings=settings,
        parser=parser,
        retriever=retriever,
        llm=llm,
        verifier=verifier,
        artifacts=artifacts,
        git=git,
        prompts=prompts,
    )
    return Services(
        settings=settings,
        parser=parser,
        embeddings=embeddings,
        vector_store=vector_store,
        retriever=retriever,
        llm=llm,
        verifier=verifier,
        artifacts=artifacts,
        git=git,
        prompts=prompts,
        orchestrator=orchestrator,
    )


@lru_cache(maxsize=1)
def get_default_services() -> Services:
    return build_services(get_settings())


def get_services(request: Request) -> Services:
    return request.app.state.services
