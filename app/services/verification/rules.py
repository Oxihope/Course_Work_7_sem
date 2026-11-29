from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from app.models.reports import Severity


class RuleType(str, Enum):
    METHOD_PATH_PRESENT = "method_path_present"
    PARAMETERS_MENTIONED = "parameters_mentioned"
    MODEL_FIELDS_MENTIONED = "model_fields_mentioned"
    CODE_BLOCK_PRESENT = "code_block_present"
    FORBIDDEN_PHRASES = "forbidden_phrases"
    MIN_LENGTH = "min_length"


class Rule(BaseModel):
    id: str
    type: RuleType
    severity: Severity
    message: str
    params: dict[str, Any] = Field(default_factory=dict)
