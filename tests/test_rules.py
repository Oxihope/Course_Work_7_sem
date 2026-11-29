from __future__ import annotations

from app.core.config import PROJECT_ROOT
from app.services.llm.stub import StubLLM
from app.services.parser.ast_parser import AstParser
from app.services.verification.rule_engine import RuleEngine

SAMPLE = PROJECT_ROOT / "examples" / "sample_api"
RULES = PROJECT_ROOT / "knowledge" / "rules" / "verification_rules.yaml"


def test_valid_stub_document_passes() -> None:
    spec = AstParser().parse_repo(SAMPLE)
    endpoint = next(item for item in spec.endpoints if item.id == "POST /users")
    text = StubLLM().render(endpoint, spec)
    result = RuleEngine.from_file(RULES).validate(text, endpoint, spec)
    assert result.passed is True
    assert [issue for issue in result.issues if issue.severity.value == "error"] == []


def test_missing_parameter_fails() -> None:
    spec = AstParser().parse_repo(SAMPLE)
    endpoint = next(item for item in spec.endpoints if item.id == "GET /users/{user_id}")
    text = StubLLM().render(endpoint, spec).replace("user_id", "unknown")
    result = RuleEngine.from_file(RULES).validate(text, endpoint, spec)
    assert result.passed is False
    assert any(issue.rule_id == "parameters_mentioned" for issue in result.issues)


def test_forbidden_phrase_fails() -> None:
    spec = AstParser().parse_repo(SAMPLE)
    endpoint = next(item for item in spec.endpoints if item.id == "GET /health")
    text = StubLLM().render(endpoint, spec) + "\n\nTODO: описание позже"
    result = RuleEngine.from_file(RULES).validate(text, endpoint, spec)
    assert result.passed is False
    assert any(issue.rule_id == "no_placeholders" for issue in result.issues)
