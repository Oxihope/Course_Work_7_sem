from __future__ import annotations

from app.core.config import PROJECT_ROOT
from app.services.artifacts.openapi_builder import build_openapi
from app.services.parser.ast_parser import AstParser

SAMPLE = PROJECT_ROOT / "examples" / "sample_api"


def test_openapi_marks_list_response_as_array() -> None:
    spec = AstParser().parse_repo(SAMPLE)
    openapi = build_openapi(spec)
    schema = openapi["paths"]["/items"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert schema["type"] == "array"
    assert schema["items"]["$ref"] == "#/components/schemas/Item"


def test_openapi_contains_component_schemas() -> None:
    spec = AstParser().parse_repo(SAMPLE)
    openapi = build_openapi(spec)
    assert "UserCreate" in openapi["components"]["schemas"]
    assert "UserResponse" in openapi["components"]["schemas"]
    assert openapi["components"]["schemas"]["UserCreate"]["properties"]["name"]["type"] == "string"
