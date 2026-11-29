from __future__ import annotations

from app.models.domain import ApiSpec, EndpointSpec
from app.models.reports import VerificationResult
from app.services.verification.rule_engine import RuleEngine


class Verifier:
    """Thin facade around the rule engine."""

    def __init__(self, engine: RuleEngine) -> None:
        self.engine = engine

    def verify(self, text: str, endpoint: EndpointSpec, api_spec: ApiSpec) -> VerificationResult:
        return self.engine.validate(text, endpoint, api_spec)
