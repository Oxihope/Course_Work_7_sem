"""Declarative rule engine used by the symbolic verifier."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import yaml

from app.models.domain import ApiSpec, EndpointSpec
from app.models.reports import Severity, VerificationIssue, VerificationResult
from app.services.verification.rules import Rule, RuleType

logger = logging.getLogger(__name__)


class RuleEngine:
    def __init__(self, rules: list[Rule]) -> None:
        self.rules = rules
        self._handlers = {
            RuleType.METHOD_PATH_PRESENT: self._check_method_path,
            RuleType.PARAMETERS_MENTIONED: self._check_parameters,
            RuleType.MODEL_FIELDS_MENTIONED: self._check_model_fields,
            RuleType.CODE_BLOCK_PRESENT: self._check_code_blocks,
            RuleType.FORBIDDEN_PHRASES: self._check_forbidden_phrases,
            RuleType.MIN_LENGTH: self._check_min_length,
        }

    @classmethod
    def from_file(cls, path: str | Path) -> "RuleEngine":
        rule_path = Path(path)
        if not rule_path.exists():
            raise FileNotFoundError(f"Rules file not found: {rule_path}")
        payload = yaml.safe_load(rule_path.read_text(encoding="utf-8")) or {}
        raw_rules = payload.get("rules", [])
        rules = [Rule.model_validate(item) for item in raw_rules]
        logger.info("Loaded %s verification rules from %s", len(rules), rule_path)
        return cls(rules)

    def validate(self, text: str, endpoint: EndpointSpec, api_spec: ApiSpec) -> VerificationResult:
        issues: list[VerificationIssue] = []
        for rule in self.rules:
            handler = self._handlers.get(rule.type)
            if handler is None:  # pragma: no cover - schema prevents this
                logger.warning("Unknown rule type: %s", rule.type)
                continue
            issues.extend(handler(rule, text, endpoint, api_spec))

        passed = not any(issue.severity == Severity.ERROR for issue in issues)
        return VerificationResult(passed=passed, issues=issues)

    def _check_method_path(
        self,
        rule: Rule,
        text: str,
        endpoint: EndpointSpec,
        api_spec: ApiSpec,
    ) -> list[VerificationIssue]:
        issues: list[VerificationIssue] = []
        if endpoint.method.upper() not in text.upper():
            issues.append(self._issue(rule, f"Не указан HTTP-метод {endpoint.method}."))
        if endpoint.path not in text:
            issues.append(self._issue(rule, f"Не указан путь {endpoint.path}."))
        return issues

    def _check_parameters(
        self,
        rule: Rule,
        text: str,
        endpoint: EndpointSpec,
        api_spec: ApiSpec,
    ) -> list[VerificationIssue]:
        issues: list[VerificationIssue] = []
        for parameter in endpoint.parameters:
            if not self._contains_token(text, parameter.name):
                issues.append(
                    self._issue(
                        rule,
                        f"Параметр «{parameter.name}» не упомянут в описании.",
                        evidence=parameter.name,
                    )
                )
        return issues

    def _check_model_fields(
        self,
        rule: Rule,
        text: str,
        endpoint: EndpointSpec,
        api_spec: ApiSpec,
    ) -> list[VerificationIssue]:
        model_kind = str(rule.params.get("model", "request"))
        model_name = endpoint.request_model if model_kind == "request" else endpoint.response_model
        if not model_name:
            return []
        model = api_spec.models.get(model_name)
        if model is None:
            return []

        issues: list[VerificationIssue] = []
        for field in model.fields:
            if not self._contains_token(text, field.name):
                issues.append(
                    self._issue(
                        rule,
                        f"Поле «{field.name}» модели {model_name} не упомянуто в описании.",
                        evidence=field.name,
                    )
                )
        return issues

    def _check_code_blocks(
        self,
        rule: Rule,
        text: str,
        endpoint: EndpointSpec,
        api_spec: ApiSpec,
    ) -> list[VerificationIssue]:
        minimum = int(rule.params.get("min_blocks", 1))
        blocks = text.count("```") // 2
        if blocks < minimum:
            return [self._issue(rule, "В описании нет примера запроса или ответа в блоке кода.")]
        return []

    def _check_forbidden_phrases(
        self,
        rule: Rule,
        text: str,
        endpoint: EndpointSpec,
        api_spec: ApiSpec,
    ) -> list[VerificationIssue]:
        phrases = rule.params.get("phrases", [])
        lowered = text.lower()
        issues: list[VerificationIssue] = []
        for phrase in phrases:
            if str(phrase).lower() in lowered:
                issues.append(self._issue(rule, f"Найдена запрещённая фраза: «{phrase}».", evidence=str(phrase)))
        return issues

    def _check_min_length(
        self,
        rule: Rule,
        text: str,
        endpoint: EndpointSpec,
        api_spec: ApiSpec,
    ) -> list[VerificationIssue]:
        minimum = int(rule.params.get("min_chars", 0))
        if len(text.strip()) < minimum:
            return [self._issue(rule, f"Описание короче {minimum} символов.")]
        return []

    @staticmethod
    def _contains_token(text: str, token: str) -> bool:
        lowered = text.lower()
        candidates = {
            token.lower(),
            token.replace("_", " ").lower(),
            token.replace("_", "").lower(),
        }
        for candidate in candidates:
            if re.search(rf"(?<![a-zа-я0-9_]){re.escape(candidate)}(?![a-zа-я0-9_])", lowered):
                return True
        return False

    @staticmethod
    def _issue(rule: Rule, message: str, evidence: str | None = None) -> VerificationIssue:
        return VerificationIssue(
            rule_id=rule.id,
            severity=rule.severity,
            message=message,
            evidence=evidence,
        )
