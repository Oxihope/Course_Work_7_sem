from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.models.domain import ApiSpec, EndpointSpec


class LLMError(RuntimeError):
    pass


@dataclass
class LLMRequest:
    system: str
    user: str
    endpoint: EndpointSpec
    api_spec: ApiSpec
    attempt: int = 0


class LLMProvider(Protocol):
    async def generate(self, request: LLMRequest) -> str: ...
